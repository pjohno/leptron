# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Real CLI and installer over a closed loopback HTTPS fixture. See docs/cli.md."""
import fcntl
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest

BASE, STABLE, NEXT, BAD = "1.0.0", "1.1.0", "1.2.0-rc.1", "1.3.0"
API = "/repos/pjohno/leptron/releases?per_page=100"
SUFFIXES = (".tar.gz", ".install.sh", ".tar.gz.sha256", ".tar.gz.sha256.sig")


def published_names(version):
    """Every asset of a published release: the CLI files, Leptron Launcher and the source archive."""
    return ["leptron-" + version + suffix for suffix in SUFFIXES] + [
        f"Leptron-Launcher-{version}-x86_64.AppImage", f"leptron-{version}-sources.tar.xz"]
BUNDLE = None


def prepare(out):
    """Produce a portable fixture. No private key or modified checkout leaves scratch."""
    out.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "src"
        shutil.copytree(Path(__file__).resolve().parents[1], tree,
                        ignore=shutil.ignore_patterns(".git", "dist", "__pycache__", "target"))
        keys = [Path(tmp) / name for name in ("old", "current")]
        for key in keys:
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
        old, current = [k.with_suffix(".pub").read_text().split()[1] for k in keys]
        (tree / "keys/leptron_allowed_signers").write_text(
            "".join(f"leptron-release ssh-ed25519 {key}\n" for key in (old, current)))
        for version in (BASE, STABLE, NEXT, BAD):
            if version == BAD:
                # Let the harness interrupt a real installer between link swap and probe failure.
                (tree / "bin/leptron").write_text(
                    '#!/bin/sh\necho "$PPID" > "$HOME/probing"\nsleep 2\nexit 1\n')
            subprocess.run([sys.executable, "-I", "-B", tree / "scripts/build-dist.py", "--out", out,
                            "--version", version, "--signing-key", keys[int(version != BASE)]],
                           check=True, stdout=subprocess.DEVNULL)
            # Complete the release with a synthetic Launcher and source archive, which the CLI only lists.
            manifest = out / f"leptron-{version}.tar.gz.sha256"
            data = manifest.read_bytes()
            for name in published_names(version)[4:]:
                (out / name).write_bytes(b"synthetic " + name.encode())
                data += f"{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}\n".encode()
            manifest.write_bytes(data)
            (out / (manifest.name + ".sig")).write_bytes(subprocess.check_output(
                ["ssh-keygen", "-q", "-Y", "sign", "-n", "leptron-release", "-f", keys[int(version != BASE)]],
                input=data))

        (out / "revoked.sig").write_bytes(subprocess.check_output(
            ["ssh-keygen", "-q", "-Y", "sign", "-n", "leptron-release", "-f", keys[0]],
            input=(out / f"leptron-{NEXT}.tar.gz.sha256").read_bytes()))

        def encode(data):
            return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()

        genesis = encode(dict(format=1, generation=1, keys=[old, current], revoked=[]))
        change = encode(dict(format=1, generation=2, parent=hashlib.sha256(genesis).hexdigest(),
                             keys=[current], revoked=[old]))
        (out / "policy").write_bytes(change)
        (out / "policy.sig").write_bytes(subprocess.check_output(
            ["ssh-keygen", "-q", "-Y", "sign", "-n", "leptron-trust-v1", "-f", keys[0]], input=change))
        shutil.copyfile(__file__, out / "qualify.py")


class Fixture(http.server.BaseHTTPRequestHandler):
    """Terminate CONNECT locally. Never forward requests or read arbitrary paths."""
    def log_message(self, *args):
        pass

    def do_CONNECT(self):
        if self.path not in ("api.github.com:443", "github.com:443"):
            self.send_error(403)
            return
        self.send_response_only(200)
        self.end_headers()
        with self.server.tls.wrap_socket(self.connection, server_side=True) as stream:
            self.connection = stream
            self.rfile = stream.makefile("rb")
            self.wfile = stream.makefile("wb")
            self.handle_one_request()

    def do_GET(self):
        data = self.server.routes.get(self.path)
        if data is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class SelfLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        root = Path(scratch.name)
        cls.bundle = BUNDLE or root / "fixture"
        if not BUNDLE:
            prepare(cls.bundle)
        cls.cert = root / "cert.pem"
        key = root / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=loopback", "-addext", "subjectAltName=DNS:github.com,DNS:api.github.com",
                        "-addext", "basicConstraints=critical,CA:FALSE", "-keyout", key, "-out", cls.cert],
                       check=True, stderr=subprocess.DEVNULL)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        cls.addClassCleanup(cls.server.server_close)
        cls.server.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.server.tls.load_cert_chain(cls.cert, key)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.stage = self.home / "temp"
        self.stage.mkdir()
        self.data = self.home / ".local/share/leptron"
        self.cli = self.home / ".local/bin/leptron"
        self.script = self.bundle / f"leptron-{BASE}.install.sh"
        self.env = dict(PATH=os.defpath, HOME=str(self.home), TMPDIR=str(self.stage),
                        https_proxy=f"http://127.0.0.1:{self.server.server_port}", SSL_CERT_FILE=str(self.cert))
        self.call("sh", self.script, "--bootstrap-trust")
        self.feed(BASE, STABLE, NEXT)

    def feed(self, *versions):
        items, routes = [], {}
        for index, version in enumerate(versions, 1):
            assets = []
            for i, name in enumerate(published_names(version), 1):
                path = f"/pjohno/leptron/releases/download/v{version}/{name}"
                routes[path] = (self.bundle / name).read_bytes()
                assets.append(dict(id=index * 10 + i, name=name, state="uploaded", size=len(routes[path]),
                                   browser_download_url="https://github.com" + path))
            items.append(dict(id=index, tag_name="v" + version, assets=assets, draft=False,
                              prerelease="-" in version, published_at="2026-12-19T12:00:00Z"))
        routes[API] = json.dumps(items).encode()
        self.server.routes = routes
        return items

    def call(self, *args, code=0):
        p = subprocess.run([*args, "--json"], env=self.env, capture_output=True, timeout=60, cwd=self.home)
        self.assertEqual(p.returncode, code, (args, p.stdout, p.stderr))
        self.assertEqual(list(self.stage.iterdir()), [])
        return json.loads(p.stdout)

    def run_cli(self, *args, code=0):
        return self.call(self.cli, "self", *args, code=code)

    def preview(self, *args):
        reply = self.run_cli(*args, "--dry-run")
        self.assertEqual(reply["state"], "planned")
        self.assertIs(reply["restart_required"], False)
        self.assertEqual(reply["plan"]["authentication"], "verified")
        return reply["digest"]

    def apply(self, *args):
        digest = self.preview(*args)
        self.assertEqual(self.preview(*args), digest)
        reply = self.run_cli(*args, "--yes", "--expect", digest)
        self.assertTrue(reply["restart_required"])
        self.assertFalse(reply["recovery_required"])
        self.assertEqual(reply["installer"]["digest"], digest)
        return reply["active_version"]

    def test_switching(self):
        library = self.home / "Android Library"
        self.call(self.cli, "library", "create", library)
        other = self.home / "notes"
        other.write_bytes(b"unrelated")
        files = [self.home / ".config/leptron/config.json", library / ".lepton-library.json", other]
        snapshot = [p.read_bytes() for p in files]
        self.assertIn(str(library), json.loads(snapshot[0])["library_selection"].values())
        self.assertEqual(self.run_cli("check")["latest_version"], STABLE)
        self.assertEqual(self.apply("update"), STABLE)
        self.assertEqual([p.read_bytes() for p in files], snapshot)
        for version in (BASE, STABLE):
            self.assertTrue(self.run_cli("status")["rollback_available"])
            self.assertEqual(self.apply("rollback"), version)
            self.assertEqual([p.read_bytes() for p in files], snapshot)
        for version in (BASE, STABLE):
            self.assertEqual(self.run_cli("update", version, "--dry-run", code=3)["reason"], "not-newer")
        self.assertEqual(self.run_cli("update", NEXT, "--dry-run", code=3)["reason"], "prerelease")
        self.assertEqual(self.apply("update", NEXT, "--prereleases"), NEXT)

    def test_changes(self):
        items = self.feed(STABLE)
        checked = ("update", "--yes", "--expect", self.preview("update"))
        items[0]["id"] += 1
        self.server.routes[API] = json.dumps(items).encode()
        self.assertEqual(self.run_cli(*checked, code=3)["reason"], "plan-changed")
        for suffix in SUFFIXES[:2]:
            self.feed(STABLE)
            routes = self.server.routes
            path = next(k for k in routes if k.endswith(suffix))
            routes[path] = bytes([routes[path][0] ^ 1]) + routes[path][1:]
            self.assertEqual(self.run_cli(*checked, code=3)["reason"], "checksum")
        items[0]["assets"].pop()
        self.server.routes[API] = json.dumps(items).encode()
        self.assertEqual(self.run_cli(*checked, code=1)["reason"], "malformed-response")
        self.feed(STABLE)
        with (self.data / ".install.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.run_cli(*checked, code=3)["status"], "busy")
        self.assertEqual(self.run_cli("status")["active_version"], BASE)
        link = self.data / "current"
        link.unlink()
        link.symlink_to("versions/" + BASE)
        self.assertEqual(self.run_cli(*checked, code=3)["reason"], "plan-changed")
        checked = ("update", "--yes", "--expect", self.preview("update"))
        self.cli.unlink()
        self.cli.symlink_to("/bin/false")
        reply = self.call(link / "bin/leptron", "self", *checked, code=3)
        self.assertEqual(reply["reason"], "command-owner")

    def test_revocation(self):
        self.assertEqual(self.apply("update", STABLE), STABLE)
        checked = ("update", "--prereleases", "--yes", "--expect", self.preview("update", "--prereleases"))
        self.assertTrue(self.run_cli("status")["rollback_available"])
        # Apply the pre-signed policy with the installed library in its own interpreter.
        subprocess.run([sys.executable, "-I", "-B", "-c", """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from leptron import self_trust
root = Path(sys.argv[2])
self_trust.advance((root / 'policy').read_bytes(), (root / 'policy.sig').read_bytes())
""", self.data / "current/lib", self.bundle], env=self.env, check=True)
        self.assertEqual(self.run_cli(*checked, code=3)["reason"], "plan-changed")
        status = self.run_cli("status")
        self.assertEqual(status["previous_version"], BASE)
        self.assertFalse(status["rollback_available"])
        self.assertEqual(status["rollback_reason"], "signature-invalid")
        self.assertEqual(self.run_cli("rollback", "--dry-run", code=3)["reason"], "signature-invalid")
        items = self.feed(NEXT)
        asset = next(a for a in items[0]["assets"] if a["name"].endswith(".sha256.sig"))
        name = asset["name"]
        sig = (self.bundle / "revoked.sig").read_bytes()
        asset["size"] = len(sig)
        self.server.routes[API] = json.dumps(items).encode()
        self.server.routes[f"/pjohno/leptron/releases/download/v{NEXT}/{name}"] = sig
        self.assertEqual(self.run_cli("update", "--prereleases", "--dry-run", code=3)["reason"],
                         "signature-invalid")

    def test_activation_failure(self):
        self.feed(BAD)
        reply = self.run_cli("update", "--yes", "--expect", self.preview("update"), code=1)
        self.assertEqual(reply["reason"], "activation-failed")
        self.assertEqual(reply["installer"]["recovery"], "restored")
        self.assertFalse(reply["restart_required"])
        self.assertFalse(reply["recovery_required"])
        self.assertEqual(self.run_cli("status")["active_version"], BASE)

    def test_interrupted_caller(self):
        self.interrupt(caller=True)

    def test_interrupted_installer(self):
        self.interrupt(caller=False)

    def interrupt(self, caller):
        self.feed(BAD)
        args = [self.cli, "self", "update", "--yes", "--expect", self.preview("update"), "--json"]
        with subprocess.Popen(args, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd=self.home) as proc:
            marker = self.home / "probing"
            deadline = time.monotonic() + 30
            while not (marker.exists() and marker.read_text().strip()):
                if proc.poll() is not None or time.monotonic() > deadline:
                    proc.kill()
                    self.fail(proc.communicate())
                time.sleep(0.02)
            folders = list(self.stage.glob("leptron-release-*"))
            self.assertEqual(len(folders), 1)
            self.assertEqual(folders[0].stat().st_mode & 0o077, 0)
            self.assertEqual(len(list(folders[0].iterdir())), 4)
            if caller:
                proc.terminate()
            else:
                child = marker.read_text().strip()
                self.assertIn(child, Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().split())
                os.kill(int(child), signal.SIGKILL)
            out, err = proc.communicate(timeout=15)
            self.assertEqual(proc.returncode, 1, (out, err))
        reply = json.loads(out)
        self.assertEqual(reply["reason"], "outcome-unknown")
        self.assertIsNone(reply["restart_required"])
        self.assertIsNone(reply["recovery_required"])
        self.assertEqual(list(self.stage.iterdir()), [])
        self.assertNotEqual(subprocess.run([self.cli, "version"], env=self.env).returncode, 0)
        self.assertIs(self.call("sh", self.script, "--recover")["recovery_required"], False)
        self.assertEqual(self.run_cli("status")["active_version"], BASE)
        self.assertEqual(self.call("sh", self.script, "--recover")["state"], "idle")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--prepare":
        prepare(Path(sys.argv[2]).resolve())
    else:
        BUNDLE = Path(__file__).resolve().parent
        unittest.main()
