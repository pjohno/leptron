# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Helpers shared by Leptron's tests."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "lib"
LEPTRON = ROOT / "bin" / "leptron"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))


class HomeTestCase(unittest.TestCase):
    """A test with its own empty HOME and no XDG variables."""

    def setUp(self):
        super().setUp()
        self.work = Path(tempfile.mkdtemp(prefix="t-"))
        self.addCleanup(self.remove_work)
        self.home = self.work / "home"
        self.home.mkdir()
        self.env = {key: os.environ[key] for key in ("PATH", "LANG", "TMPDIR") if key in os.environ}
        self.env["HOME"] = str(self.home)

    def remove_work(self):
        for parent, dirs, files in os.walk(str(self.work)):
            for name in dirs:
                path = os.path.join(parent, name)
                if not os.path.islink(path):
                    os.chmod(path, 0o700)
        shutil.rmtree(str(self.work), ignore_errors=True)

    def leptron(self, *args, program=LEPTRON, env=None, check=None, timeout=60):
        """Run the leptron command; returns (exit code, stdout, stderr)."""
        result = subprocess.run([str(program)] + [str(a) for a in args], env=env or self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True, timeout=timeout, stdin=subprocess.DEVNULL)
        if check is not None:
            self.assertEqual(result.returncode, check, result.stdout + result.stderr)
        return result.returncode, result.stdout, result.stderr

    def leptron_json(self, *args, check=0, **kwargs):
        code, out, err = self.leptron(*args, check=check, **kwargs)
        return json.loads(out)


def inventory(root):
    """Every path below ROOT with its type, mode, link target and size."""
    found = {}
    root = str(root)
    for parent, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(parent, name)
            st = os.lstat(path)
            rel = os.path.relpath(path, root)
            if os.path.islink(path):
                found[rel] = ("l", os.readlink(path))
            elif os.path.isdir(path):
                found[rel] = ("d", st.st_mode & 0o7777)
            else:
                with open(path, "rb") as handle:
                    data = handle.read()
                found[rel] = ("f", st.st_mode & 0o7777, len(data), hashlib.sha256(data).hexdigest())
    return found


_HELPER = []


def built_helper():
    """The APK reader as the distribution builds it (built once per run)."""
    if not _HELPER:
        import atexit
        import tarfile
        out = Path(tempfile.mkdtemp(prefix="helper-"))
        atexit.register(shutil.rmtree, str(out), True)
        subprocess.run([sys.executable, "-I", "-B", str(ROOT / "scripts/build-dist.py"), "--out", str(out)],
                       check=True, stdout=subprocess.DEVNULL)
        archive = next(out.glob("leptron-*.tar.gz"))
        with tarfile.open(str(archive)) as bundle:
            member = next(m for m in bundle.getmembers() if m.name.endswith("lib/leptron/apk-info-extractor"))
            data = bundle.extractfile(member).read()
        helper = out / "apk-info-extractor"
        helper.write_bytes(data)
        helper.chmod(0o755)
        _HELPER.append(helper)
    return _HELPER[0]


def png_pixels(path):
    """(width, height, rows of (r, g, b, a)) of an 8-bit RGB or RGBA PNG."""
    import struct
    import zlib
    data = Path(path).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, {}
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunks.setdefault(kind, []).append(data[pos + 8:pos + 8 + length])
        pos += 12 + length
    width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", chunks[b"IHDR"][0])
    assert (depth, interlace) == (8, 0) and colour in (2, 6), "tests read 8-bit RGB and RGBA PNGs only"
    size = 4 if colour == 6 else 3
    raw = zlib.decompress(b"".join(chunks[b"IDAT"]))
    stride, rows, previous = width * size, [], bytearray(width * size)
    for y in range(height):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for x in range(stride):
            a = line[x - size] if x >= size else 0
            b = previous[x]
            c = previous[x - size] if x >= size else 0
            if kind == 1:
                line[x] = (line[x] + a) & 255
            elif kind == 2:
                line[x] = (line[x] + b) & 255
            elif kind == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append([tuple(line[i:i + size]) + (255,) * (4 - size) for i in range(0, stride, size)])
        previous = line
    return width, height, rows


class Signer:
    def __init__(self, folder, namespace="lepton-release"):
        self.key = folder / "key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(self.key)],
                       check=True)
        public = (folder / "key.pub").read_text().split()
        self.keys = folder / "allowed_signers"
        self.keys.write_text('lepton-release namespaces="{}" {} {}\n'.format(namespace, public[0], public[1]))

    def sign(self, data, namespace="lepton-release"):
        path = self.key.parent / "to-sign"
        path.write_bytes(data)
        subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(self.key), "-n", namespace, str(path)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        signature = Path(str(path) + ".sig").read_bytes()
        os.unlink(str(path) + ".sig")
        return signature
