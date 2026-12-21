# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Ephemeral release keys, offline asset responses and an isolated installation."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tarfile
import unittest
from unittest import mock

from support import HomeTestCase, ROOT
import leptron
from leptron import paths, releases, self_auth as auth, self_releases, self_trust as trust


@unittest.skipUnless(shutil.which("ssh-keygen"), "needs OpenSSH")
class Authentication(HomeTestCase):
    def setUp(self):
        super().setUp()
        self.version = "0.1.0-dev.25"
        self.names = self_releases.asset_names(self.version)
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        folder = paths.versions_dir() / leptron.__version__
        (folder / "bin").mkdir(parents=True)
        (folder / "bin/leptron").touch()
        (folder / "VERSION").write_text(leptron.__version__)
        (folder / "INSTALL-RECORD.json").write_text(json.dumps({"version": leptron.__version__}))
        paths.current_link().symlink_to("versions/" + leptron.__version__)
        program = mock.patch.object(leptron, "PROGRAM", folder)
        program.start()
        self.addCleanup(program.stop)
        self.first, self.second = self.key("first"), self.key("second")
        self.bundle = folder / trust.KEY_FILE
        self.bundle.parent.mkdir()
        self.bundle.write_text(self.line(self.first))
        with trust._locked(paths.data_dir(), paths.state_dir(), create=True) as records:
            self.root = trust._finish_trust(*records, trust.bundled_keys(folder))
        self.anchor = paths.data_dir() / "release-trust/anchor.json"
        self.history = paths.state_dir() / "release-trust/history.json"
        self.files = {"archive": b"synthetic archive", "installer": b"never execute this",
                      "launcher": b"Leptron Launcher image", "sources": b"corresponding source"}
        self.sign_files()
        self.requests = []

    def key(self, name):
        key = self.work / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        return key

    def public(self, key):
        return key.with_suffix(".pub").read_text().split()[1]

    def line(self, key):
        return f"leptron-release ssh-ed25519 {self.public(key)}\n"

    def sign(self, key, data, namespace="leptron-release"):
        return subprocess.check_output(["ssh-keygen", "-Y", "sign", "-q", "-n", namespace, "-f", str(key)],
                                       input=data)

    def sign_files(self, key=None):
        data = "".join(hashlib.sha256(self.files[k]).hexdigest() + "  " + self.names[k] + "\n"
                       for k in auth.PAYLOADS if k in self.files).encode()
        self.files.update(manifest=data, signature=self.sign(key or self.first, data))

    def release(self):
        tag = "v" + self.version
        url = f"https://github.com/pjohno/leptron/releases/download/{tag}/"
        return dict(tag_name=tag, draft=False, prerelease=True, published_at="2026-12-19T12:30:00Z",
                    assets=[dict(name=self.names[k], state="uploaded", size=len(v),
                                 browser_download_url=url + self.names[k]) for k, v in self.files.items()])

    def _open(self, url, accept):
        name = url.split("/")[-1]
        kind = next(k for k, v in self.names.items() if name == v)
        self.requests.append(kind)
        return io.BytesIO(self.files[kind])

    def refuse(self, reason, release=None):
        with self.assertRaises(releases.ReleaseError) as exc:
            with auth.stage(release or self.release(), self):
                self.fail("Unauthenticated release reached the caller")
        self.assertEqual(exc.exception.reason, reason)

    def test_verified_private_stage_and_recheck(self):
        with auth.stage(self.release(), self) as result:
            self.assertEqual(self.requests, ["manifest", "signature", "archive", "installer"])
            self.assertEqual(result.directory.stat().st_mode & 0o777, 0o700)
            self.assertEqual(result.archive.read_bytes(), self.files["archive"])
            report = json.loads(json.dumps(result.as_dict()))
            self.assertEqual(report["authentication"], "verified")
            self.assertEqual(report["trust_generation"], 1)
            self.assertEqual(report["sha256"][result.installer.name], releases.sha256_file(result.installer))
            result.archive.write_bytes(b"changed after staging")
            with self.assertRaises(releases.ReleaseError):
                result.recheck()
        self.assertFalse(result.directory.exists())

    def test_launcher_and_sources_are_checksummed_but_never_downloaded(self):
        with auth.stage(self.release(), self) as result:
            self.assertEqual(self.requests, ["manifest", "signature", "archive", "installer"])
            self.assertEqual(result.launcher_sha256, hashlib.sha256(self.files["launcher"]).hexdigest())
            self.assertEqual(result.sources_sha256, hashlib.sha256(self.files["sources"]).hexdigest())
            self.assertEqual(len(self.files["manifest"].splitlines()), 4)
            result.recheck()
            self.assertEqual(set(result.as_dict()["sha256"]), {self.names[k] for k in auth.PAYLOADS})
        self.assertFalse(result.directory.exists())
        # Their size is not limited by the CLI, which never fetches them.
        item = self.release()
        for asset in item["assets"]:
            if asset["name"] in (self.names["launcher"], self.names["sources"]):
                asset["size"] = auth.LIMITS["archive"] * 4
        with auth.stage(item, self):
            pass

    def test_published_release_needs_all_four_payloads(self):
        # Every asset is required: a release without the Launcher or the sources is malformed.
        for kind in ("launcher", "sources"):
            release = self.release()
            release["assets"] = [a for a in release["assets"] if a["name"] != self.names[kind]]
            self.refuse("malformed-response", release)
        # The signed checksums must list all four, even when shorter lists are validly signed.
        lines = self.files["manifest"].splitlines(keepends=True)
        for data in (b"".join(lines[:2]), b"".join(lines[:3]), b"".join(lines[:2] + lines[3:])):
            self.files.update(manifest=data, signature=self.sign(self.first, data))
            self.refuse("manifest")
        # Only canonical order, and nothing else may be added.
        for data in (lines[2] + lines[0] + lines[1] + lines[3], b"".join(lines[:2] + [lines[3], lines[2]]),
                     b"".join(lines) + lines[2], b"".join(lines) + lines[3],
                     b"".join(lines[:2]) + lines[2].replace(b"Leptron-Launcher", b"Other-Launcher") + lines[3],
                     b"".join(lines[:3]) + lines[3].replace(b"-sources.tar.xz", b"-sources.tar.gz"),
                     b"".join(lines[:3]) + lines[3].replace(b"leptron-", b"Leptron-Launcher-")):
            self.files.update(manifest=data, signature=self.sign(self.first, data))
            self.refuse("manifest")
        self.assertNotIn("archive", self.requests)
        # An unexpected extra asset is still refused.
        release = self.release()
        release["assets"].append(dict(release["assets"][0], name="leptron-%s.zip" % self.version))
        self.refuse("malformed-response", release)

    def test_wrong_namespace_and_missing_signature(self):
        self.files["signature"] = self.sign(self.first, self.files["manifest"], "lepton-release")
        self.refuse("signature-invalid")
        self.assertEqual(self.requests, ["manifest", "signature"])
        del self.files["signature"]
        self.refuse("malformed-response")

    def test_candidate_cannot_supply_trust(self):
        data = self.line(self.second).encode()
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as archive:
            info = tarfile.TarInfo("leptron-" + self.version + "/" + trust.KEY_FILE)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        self.files["archive"] = out.getvalue()
        self.sign_files(self.second)
        self.bundle.write_bytes(data)
        self.refuse("signature-invalid")
        self.assertNotIn("archive", self.requests)
        self.assertEqual(trust.load(), self.root)

    def test_wrong_identity_and_conflicting_bootstrap(self):
        self.bundle.write_text(self.line(self.first).replace("leptron-release", "lepton-release"))
        with self.assertRaises(releases.ReleaseError):
            trust.bundled_keys(leptron.PROGRAM)
        with self.assertRaises(releases.ReleaseError), trust._locked(paths.data_dir(), paths.state_dir()) as records:
            trust._finish_trust(*records, [self.public(self.second)])

    def test_signed_but_malformed_manifests(self):
        valid = self.files["manifest"]
        first, second = valid.splitlines(keepends=True)[:2]
        for data in [first, first + first, second + first, valid + b"\n", valid + second,
                     valid.replace(b"  ", b" *"), valid.replace(b"leptron-", b"../leptron-"),
                     valid.replace(b"dev.25", b"dev.26"), b"\xff"]:
            with self.subTest(data=data):
                self.files.update(manifest=data, signature=self.sign(self.first, data))
                self.refuse("manifest")
        self.assertNotIn("installer", self.requests)

    def test_tampered_payloads_and_manifest(self):
        for kind in ("archive", "installer", "manifest"):
            original = self.files[kind]
            self.files[kind] = b"x" + original[1:]
            self.refuse("signature-invalid" if kind == "manifest" else "checksum")
            self.files[kind] = original

    def test_bad_sizes_and_cleanup_on_failure(self):
        item = self.release()
        item["assets"][0]["size"] += 1
        staging = self.work / "staging"
        staging.mkdir()
        with mock.patch("tempfile.tempdir", str(staging)):
            self.refuse("incomplete", item)
            self.assertEqual(list(staging.iterdir()), [])
        item["assets"][0]["size"] = auth.LIMITS["archive"] + 1
        self.refuse("size", item)

    def change(self, current, key, revoked):
        return trust.encode(dict(format=1, generation=current["generation"] + 1,
                                 parent=trust.digest(trust.encode(current)), keys=[self.public(key)],
                                 revoked=revoked))

    def rotate(self):
        change = self.change(self.root, self.second, self.root["keys"])
        return trust.advance(change, self.sign(self.first, change, trust.POLICY_NAMESPACE))

    def test_rotation_survives_old_bundled_keys_and_rejects_reinstatement(self):
        with auth.stage(self.release(), self) as old:
            new = self.rotate()
            with self.assertRaises(releases.ReleaseError):
                old.recheck()
        self.assertEqual(trust.load(), new)
        self.assertEqual(trust.bundled_keys(leptron.PROGRAM), self.root["keys"])
        self.refuse("signature-invalid")
        self.sign_files(self.second)
        with auth.stage(self.release(), self) as result:
            self.assertEqual(result.generation, 2)
        change = self.change(new, self.first, sorted(new["keys"] + new["revoked"]))
        with self.assertRaises(releases.ReleaseError):
            trust.advance(change, self.sign(self.second, change, trust.POLICY_NAMESPACE))

    def test_unauthorised_wrong_parent_and_replayed_policy(self):
        change = self.change(self.root, self.second, self.root["keys"])
        for key, namespace, data in [(self.second, trust.POLICY_NAMESPACE, change),
                                     (self.first, trust.RELEASE_NAMESPACE, change),
                                     (self.first, trust.POLICY_NAMESPACE, change.replace(b'"generation":2', b'"generation":9')),
                                     (self.first, trust.POLICY_NAMESPACE, self.change(self.root, self.second, []))]:
            with self.assertRaises(releases.ReleaseError):
                trust.advance(data, self.sign(key, data, namespace))
            self.assertEqual(trust.load(), self.root)
        self.rotate()
        with self.assertRaises(releases.ReleaseError):
            trust.advance(change, self.sign(self.second, change, trust.POLICY_NAMESPACE))

    def test_missing_inconsistent_or_obsolete_state_never_falls_back(self):
        old = self.history.read_bytes()
        old_anchor = self.anchor.read_bytes()
        self.rotate()
        for path, obsolete in [(self.anchor, old_anchor), (self.history, old)]:
            valid = path.read_bytes()
            for data in (obsolete, b"{", b"[]\n", None):
                if data is None:
                    path.unlink()
                else:
                    path.write_bytes(data)
                self.refuse("trust-invalid")
                with self.assertRaises(releases.ReleaseError), trust._locked(paths.data_dir(), paths.state_dir()) as records:
                    trust._finish_trust(*records)
                path.write_bytes(valid)
                path.chmod(0o600)
        self.assertEqual(self.requests, [])

    def test_interrupted_policy_write_blocks_authentication(self):
        write = trust._write

        def interrupt(path, data):
            if path == self.anchor:
                raise OSError("interrupted")
            write(path, data)

        with mock.patch.object(trust, "_write", side_effect=interrupt), self.assertRaises(releases.ReleaseError):
            self.rotate()
        self.refuse("trust-invalid")
        with trust._locked(paths.data_dir(), paths.state_dir()) as records:
            self.assertEqual(trust._finish_trust(*records)["generation"], 2)
        self.refuse("signature-invalid")

    def test_signed_history_reverified_even_with_matching_local_digest(self):
        self.rotate()
        entries = trust.decode(self.history.read_bytes())
        entries[1]["signature"] = self.sign(self.second, trust.encode(entries[1]["policy"]),
                                            trust.POLICY_NAMESPACE).decode()
        tampered = trust.encode(entries)
        self.history.write_bytes(tampered)
        anchor = trust.decode(self.anchor.read_bytes())
        self.anchor.write_bytes(trust.encode(dict(anchor, history=trust.digest(tampered))))
        self.refuse("signature-invalid")

    def test_missing_verifier_and_unsafe_storage(self):
        with mock.patch.object(shutil, "which", return_value=None):
            self.refuse("no-ssh-keygen")
        self.anchor.chmod(0o644)
        self.refuse("trust-invalid")
        self.anchor.chmod(0o600)
        elsewhere = self.work / "copied"
        self.history.rename(elsewhere)
        self.history.symlink_to(elsewhere)
        self.refuse("trust-invalid")

    def test_builder_two_entries_signature_and_unsigned_rebuild(self):
        spec = importlib.util.spec_from_file_location("builder", ROOT / "scripts/build-dist.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        source = self.work / "source"
        for path in ("lib/leptron/installer.py", "scripts/install-preamble.sh"):
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / path, source / path)
        (source / "keys").mkdir()
        shutil.copy(self.bundle, source / trust.KEY_FILE)
        out = self.work / "out"
        args = ["build-dist.py", "--out", str(out), "--version", self.version]
        with mock.patch.object(builder, "ROOT", source), mock.patch.object(builder, "extractor_files", return_value=[]), \
                contextlib.redirect_stdout(io.StringIO()):
            with mock.patch("sys.argv", args + ["--signing-key", str(self.first)]):
                builder.main()
            self.assertFalse((out / self.names["launcher"]).exists())
            self.assertFalse((out / self.names["sources"]).exists())
            self.files = {k: (out / name).read_bytes() for k, name in self.names.items()
                          if k not in ("launcher", "sources")}
            # A CLI-only build is validly signed but internal: it cannot be a published release.
            policy = trust.load()
            sums = auth.authenticate_manifest(self.files["manifest"], self.files["signature"], self.names, policy)
            self.assertEqual(len(sums), 2)
            self.refuse("malformed-response")
            with mock.patch("sys.argv", args + ["--signing-key", str(self.second)]), self.assertRaises(releases.ReleaseError):
                builder.main()
            with mock.patch("sys.argv", args):
                builder.main()
            self.assertFalse((out / self.names["signature"]).exists())

    def test_builder_launcher_carries_its_own_signed_cli(self):
        spec = importlib.util.spec_from_file_location("build_dist_launcher", ROOT / "scripts/build-dist.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        source = self.work / "source"
        for path in ("lib/leptron/installer.py", "scripts/install-preamble.sh"):
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / path, source / path)
        (source / "keys").mkdir()
        shutil.copy(self.bundle, source / trust.KEY_FILE)
        out, cache = self.work / "out", self.work / "cache"
        seen = {}

        def image(path, args, version, embedded):
            seen.update(embedded)
            path.write_bytes(b"image with " + b"".join(sorted(name.encode() for name in seen)))
            return hashlib.sha256(path.read_bytes()).hexdigest()

        args = ["build-dist.py", "--out", str(out), "--version", self.version, "--launcher",
                "--appimage-cache", str(cache), "--signing-key", str(self.first)]
        with mock.patch.object(builder, "ROOT", source), mock.patch.object(builder, "extractor_files", return_value=[]), \
                mock.patch.object(builder, "launcher_image", side_effect=image), \
                contextlib.redirect_stdout(io.StringIO()), mock.patch("sys.argv", args):
            builder.main()
        self.files = {k: (out / name).read_bytes() for k, name in self.names.items() if k != "sources"}
        self.assertFalse((out / self.names["sources"]).exists())
        # The image carries the CLI's own two-line checksums and a signature over exactly those.
        self.assertEqual(set(seen), {self.names[k] for k in ("archive", "installer", "manifest", "signature")})
        inner = seen[self.names["manifest"]]
        self.assertEqual(inner, b"".join(self.files["manifest"].splitlines(keepends=True)[:2]))
        trust.verify(inner, seen[self.names["signature"]], trust.bundled_keys(source), trust.RELEASE_NAMESPACE)
        self.assertEqual(seen[self.names["archive"]], self.files["archive"])
        # Without --sources the build lists and signs three payloads: internal only, never published.
        self.assertEqual(len(self.files["manifest"].splitlines()), 3)
        self.assertNotIn("sources", self.files)
        self.refuse("malformed-response")
        # Release preparation adds the source archive as the fourth payload, and the CLI accepts that.
        def archive(path, cache, version):
            self.assertEqual(cache, self.work / "sources-cache")
            path.write_bytes(b"sources of " + version.encode())
            return hashlib.sha256(path.read_bytes()).hexdigest()

        with mock.patch.object(builder, "ROOT", source), mock.patch.object(builder, "extractor_files", return_value=[]), \
                mock.patch.object(builder, "launcher_image", side_effect=image), \
                mock.patch.object(builder, "source_archive", side_effect=archive), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch("sys.argv", args + ["--sources", str(self.work / "sources-cache")]):
            builder.main()
        self.files = {k: (out / name).read_bytes() for k, name in self.names.items()}
        self.assertEqual([line.split()[1] for line in self.files["manifest"].decode().splitlines()],
                         [self.names[k] for k in auth.PAYLOADS])
        # The image still carries only the CLI's own two lines.
        self.assertEqual(seen[self.names["manifest"]], b"".join(self.files["manifest"].splitlines(keepends=True)[:2]))
        with auth.stage(self.release(), self) as result:
            self.assertEqual(result.launcher_sha256, hashlib.sha256(self.files["launcher"]).hexdigest())
            self.assertEqual(result.sources_sha256, hashlib.sha256(self.files["sources"]).hexdigest())
            self.assertNotIn("launcher", self.requests)
            self.assertNotIn("sources", self.requests)
        # A CLI-only rebuild removes the stale image and signature.
        with mock.patch.object(builder, "ROOT", source), mock.patch.object(builder, "extractor_files", return_value=[]), \
                contextlib.redirect_stdout(io.StringIO()), mock.patch("sys.argv", args[:5]):
            builder.main()
        self.assertFalse((out / self.names["launcher"]).exists())
        self.assertFalse((out / self.names["sources"]).exists())
        self.assertFalse((out / self.names["signature"]).exists())
        self.assertEqual(len((out / self.names["manifest"]).read_bytes().splitlines()), 2)

    def test_builder_sources_need_the_launcher_and_a_clean_checkout(self):
        spec = importlib.util.spec_from_file_location("build_dist_sources", ROOT / "scripts/build-dist.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        args = ["build-dist.py", "--out", str(self.work / "out"), "--version", self.version,
                "--sources", str(self.work / "cache")]
        with mock.patch("sys.argv", args), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            builder.main()
        source = self.work / "checkout"
        source.mkdir()
        git = ["git", "-C", str(source), "-c", "user.name=test", "-c", "user.email=test@invalid"]
        subprocess.run(git + ["init", "-q"], check=True)
        (source / "file").write_text("committed\n")
        subprocess.run(git + ["add", "file"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "test"], check=True)
        (source / "untracked").write_text("not in the published source\n")
        target = self.work / self.names["sources"]
        with mock.patch.object(builder, "ROOT", source), self.assertRaises(SystemExit) as refused:
            builder.source_archive(target, self.work / "cache", self.version)
        self.assertIn("clean git checkout", str(refused.exception))
        self.assertFalse(target.exists())
