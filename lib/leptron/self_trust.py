# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Standalone release trust. Only an explicit trusted initial install may bootstrap."""
from leptron.release_signature import ReleaseError, valid_ssh_signature

# BEGIN standalone trust core
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

SIGNATURE_LIMIT = 16384

SIGNER = "leptron-release"
RELEASE_NAMESPACE = "leptron-release"
POLICY_NAMESPACE = "leptron-trust-v1"
KEY_FILE = "keys/leptron_allowed_signers"
MAX_HISTORY = 1024 * 1024


def invalid(message):
    return ReleaseError("trust-invalid", message)


def check_keys(keys):
    if not isinstance(keys, list) or not 1 <= len(keys) <= 32:
        raise invalid("Expected 1–32 Leptron release keys.")
    for key in keys:
        if not isinstance(key, str) or len(key) != 68:
            raise invalid("Invalid Ed25519 release key.")
        try:
            wire = base64.b64decode(key, validate=True)
        except ValueError:
            raise invalid("Invalid Ed25519 key encoding.") from None
        if len(wire) != 51 or not wire.startswith(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"):
            raise invalid("Expected an OpenSSH Ed25519 public key.")
    if len(set(keys)) != len(keys):
        raise invalid("Duplicate Leptron signing key.")
    return keys


def bundled_keys(program):
    path = Path(program) / KEY_FILE
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16384:
        raise invalid("Missing or invalid Leptron bootstrap key file.")
    keys = []
    for line in path.read_text(encoding="ascii").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 3 or parts[:2] != [SIGNER, "ssh-ed25519"]:
            raise invalid("Unexpected Leptron signer or key type.")
        keys.append(parts[2])
    return check_keys(keys)


def verify(data, signature, keys, namespace):
    """Use only exact principals and Ed25519 keys, never candidate signer options."""
    if not isinstance(signature, bytes) or not 0 < len(signature) <= SIGNATURE_LIMIT:
        raise ReleaseError("signature-invalid", "Missing or oversized signature.")
    if (not signature.startswith(b"-----BEGIN SSH SIGNATURE-----\n")
            or not signature.endswith(b"-----END SSH SIGNATURE-----\n")
            or signature.count(b"-----BEGIN SSH SIGNATURE-----") != 1):
        raise ReleaseError("signature-invalid", "Expected one detached OpenSSH signature.")
    with tempfile.TemporaryDirectory(prefix="leptron-verify-") as tmp:
        message, sig, allowed = (Path(tmp) / name for name in ("message", "signature", "allowed_signers"))
        message.write_bytes(data)
        sig.write_bytes(signature)
        allowed.write_text("".join(f"{SIGNER} ssh-ed25519 {k}\n" for k in check_keys(keys)), encoding="ascii")
        if not valid_ssh_signature(message, sig, allowed, SIGNER, namespace):
            raise ReleaseError("signature-invalid", "Signature not authorised by the current Leptron trust policy.")


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def decode(data):
    try:
        value = json.loads(data.decode("ascii"))
        if encode(value) == data:
            return value
    except (ValueError, RecursionError):
        pass
    raise invalid("Malformed or non-canonical Leptron trust data.")


def transition(current, data, signature):
    """Each signed successor binds the preceding policy. Removal permanently revokes a key."""
    if len(data) > 65536:
        raise invalid("Oversized Leptron policy.")
    verify(data, signature, current["keys"], POLICY_NAMESPACE)
    proposal = decode(data)
    if not isinstance(proposal, dict):
        raise invalid("Expected a trust policy object.")
    keys = check_keys(proposal.get("keys"))
    if set(keys).intersection(current["revoked"]):
        raise invalid("A revoked key cannot be restored.")
    revoked = sorted(set(current["revoked"]) | (set(current["keys"]) - set(keys)))
    expected = {"format": 1, "generation": current["generation"] + 1, "parent": digest(encode(current)),
                "keys": keys, "revoked": revoked}
    if encode(expected) != data:
        raise invalid("Trust change must extend the current policy and preserve revocations.")
    return expected


def _write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            os.replace(tmp, path)
            fd = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            tmp.unlink(missing_ok=True)


def _read(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
            or info.st_size > MAX_HISTORY or info.st_nlink != 1):
        raise invalid("Unsafe trust file.")
    return path.read_bytes()


@contextlib.contextmanager
def _locked(data_dir, state_dir, create=False):
    root = Path(data_dir) / "release-trust"
    state = Path(state_dir) / "release-trust"
    try:
        for folder in (root, state):
            if create:
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = folder.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise invalid("Unsafe Leptron trust directory.")
        fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield root / "anchor.json", state / "history.json"
        finally:
            os.close(fd)
    except (OSError, ValueError, RecursionError) as exc:
        raise invalid(f"Leptron trust storage is unavailable or damaged ({exc}).") from None


def _anchor(entries):
    return encode({"format": 1, "root": digest(encode(entries[0])),
                   "generation": len(entries), "history": digest(encode(entries))})


def _replay(data):
    entries = decode(data)
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        raise invalid("Invalid trust history.")
    root = {"format": 1, "generation": 1, "keys": check_keys(entries[0].get("keys")), "revoked": []}
    if encode(root) != encode(entries[0]):
        raise invalid("Trust history and installation anchor disagree.")
    current = root
    for entry in entries[1:]:
        if (not isinstance(entry, dict) or set(entry) != {"policy", "signature"}
                or not isinstance(entry["signature"], str)):
            raise invalid("Malformed signed trust change.")
        current = transition(current, encode(entry["policy"]), entry["signature"].encode("ascii"))
    return entries, current


def _load(anchor, history):
    if os.path.lexists(anchor.with_name("pending.json")):
        raise invalid("Interrupted trust change. Run the installer with --recover.")
    entries, current = _replay(_read(history))
    if _read(anchor) != _anchor(entries):
        raise invalid("Trust history and installation anchor disagree.")
    return entries, current


def _finish_trust(anchor, history, initial=None, checkpoint=lambda _: None):
    """Roll forward only a transaction with a known root and an exact predecessor."""
    pending = anchor.with_name("pending.json")
    if initial is not None:
        # Initial keys are pinned by the committed, explicitly requested install.
        entries = [{"format": 1, "generation": 1, "keys": check_keys(initial), "revoked": []}]
        if os.path.lexists(pending):
            raise invalid("Unexpected policy change during bootstrap.")
        for path, expected in ((anchor, _anchor(entries)), (history, encode(entries))):
            if os.path.lexists(path) and _read(path) != expected:
                raise invalid("Conflicting initial trust state.")
    elif os.path.lexists(pending):
        entries, _ = _replay(_read(pending))
        if (len(entries) < 2 or _read(anchor) not in (_anchor(entries[:-1]), _anchor(entries))
                or _read(history) not in (encode(entries[:-1]), encode(entries))):
            raise invalid("Pending policy does not extend the recorded trust state.")
    else:
        return _load(anchor, history)[1]
    _write(history, encode(entries))
    checkpoint("after-trust-history")
    _write(anchor, _anchor(entries))
    checkpoint("after-trust-anchor")
    if initial is None:
        pending.unlink()
    return _load(anchor, history)[1]
# END standalone trust core


from leptron import paths


def load():
    with _locked(paths.data_dir(), paths.state_dir()) as records:
        return _load(*records)[1]


def advance(data, signature):
    """Lock in installer order. A pending installation must finish before rotation."""
    fd = os.open(paths.data_dir(), os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if os.path.lexists(paths.data_dir() / "install-transaction.json"):
            raise invalid("An installation needs recovery before trust can change.")
        with _locked(paths.data_dir(), paths.state_dir()) as (anchor, history):
            entries, current = _load(anchor, history)
            successor = transition(current, data, signature)
            entries.append({"policy": successor, "signature": signature.decode("ascii")})
            proposed = encode(entries)
            if len(proposed) > MAX_HISTORY:
                raise invalid("Trust history is too large.")
            _write(anchor.with_name("pending.json"), proposed)
            return _finish_trust(anchor, history)
    finally:
        os.close(fd)
