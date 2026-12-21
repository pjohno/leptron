# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
"""Authenticate Leptron in temporary private staging. Never execute a staged file."""
import contextlib
import http.client
from pathlib import Path
import tempfile

from leptron import releases, self_releases, self_trust
from leptron.releases import ReleaseError

LIMITS = {"manifest": releases.MANIFEST_LIMIT, "signature": releases.SIGNATURE_LIMIT,
          "installer": 1024 * 1024, "archive": 512 * 1024 * 1024}


# Canonical checksum lines. A published release lists all four payloads. Internal development builds
# may stop after the installer (CLI only) or after the Launcher (no source archive).
PAYLOADS = ("archive", "installer", "launcher", "sources")


def manifest_bytes(names, sums):
    """Canonical order: archive, installer, Launcher, sources; each optional line needs the one before."""
    kinds = list(PAYLOADS[:2])
    for kind in PAYLOADS[2:]:
        if names[kind] not in sums:
            break
        kinds.append(kind)
    return "".join(f"{sums[names[k]]}  {names[k]}\n" for k in kinds).encode("ascii")


def authenticate_manifest(data, signature, names, policy, complete=False):
    """complete: require all four payloads, as every published release must list them."""
    if len(data) > LIMITS["manifest"]:
        raise ReleaseError("manifest", "Oversized Leptron manifest.")
    self_trust.verify(data, signature, policy["keys"], self_trust.RELEASE_NAMESPACE)
    try:
        sums = releases.parse_manifest(data.decode("ascii"), names,
                                       optional=(names["launcher"], names["sources"]))
    except UnicodeError:
        raise ReleaseError("manifest", "Expected an ASCII checksum manifest.") from None
    if manifest_bytes(names, sums) != data:
        raise ReleaseError("manifest", "Expected the archive, installer, Launcher and sources in canonical order.")
    if complete and len(sums) != len(PAYLOADS):
        raise ReleaseError("manifest", "A published release must list the archive, installer, Launcher and "
                           "sources in its signed checksums.")
    return sums


class Authenticated(releases.Verified):
    """Paths are valid only within the staging context. Recheck at any later handoff."""

    def __init__(self, directory, version, names, sums, policy, manifest):
        super().__init__(directory, names, sums, "signed")
        self.version = version
        self.policy_digest = self_trust.digest(self_trust.encode(policy))
        self.generation = policy["generation"]
        self.manifest_digest = self_trust.digest(manifest)
        self.launcher_sha256 = sums.get(names["launcher"])
        self.sources_sha256 = sums.get(names["sources"])

    def recheck(self):
        policy = self_trust.load()
        if self.policy_digest != self_trust.digest(self_trust.encode(policy)):
            raise ReleaseError("trust-changed", "The trusted Leptron signing policy changed.")
        for kind in ("manifest", "signature"):
            path = self.directory / self.names[kind]
            if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMITS[kind]:
                raise ReleaseError("manifest", "Staged authentication files are missing or unsafe.")
        data = (self.directory / self.names["manifest"]).read_bytes()
        signature = (self.directory / self.names["signature"]).read_bytes()
        if self_trust.digest(data) != self.manifest_digest:
            raise ReleaseError("manifest", "The staged checksum manifest changed.")
        sums = authenticate_manifest(data, signature, self.names, policy, complete=True)
        for path in (self.archive, self.installer):
            if (path.is_symlink() or not path.is_file()
                    or releases.sha256_file(path) != sums[path.name]):
                raise ReleaseError("checksum", f"{path.name} does not match its signed checksum.")

    def as_dict(self):
        return {"status": "ok", "product": "leptron", "version": self.version,
                "repository": self_releases.REPOSITORY, "authentication": "verified",
                "signer": self_trust.SIGNER, "namespace": self_trust.RELEASE_NAMESPACE,
                "trust_generation": self.generation, "policy_sha256": self.policy_digest,
                "manifest_sha256": self.manifest_digest, "sha256": dict(self.sums)}


def _fetch(transport, asset, path):
    remaining = asset["size"]
    try:
        with transport._open(asset["browser_download_url"], "application/octet-stream") as response:
            with path.open("xb") as output:
                while remaining:
                    block = response.read(min(remaining, 1024 * 1024))
                    if not block:
                        break
                    output.write(block)
                    remaining -= len(block)
                if remaining or response.read(1):
                    raise ReleaseError("incomplete", f"Unexpected size for {path.name}.")
    except (OSError, http.client.HTTPException) as exc:
        raise ReleaseError("download", f"Could not stage {path.name} ({exc}).") from None


@contextlib.contextmanager
def stage(item, transport=None):
    """Authenticate the metadata files before fetching either payload. No reusable cache."""
    candidate = self_releases.candidate(item)
    if candidate is None:
        raise ReleaseError("draft", "Draft releases cannot be authenticated for update.")
    version = candidate.tag[1:]
    names = self_releases.asset_names(version)
    assets = {a["name"]: dict(a) for a in item["assets"]}
    for kind, name in names.items():
        if kind in self_releases.NOT_DOWNLOADED:
            continue  # Listed and checksummed, never downloaded by the CLI.
        if assets[name]["size"] > LIMITS[kind]:
            raise ReleaseError("size", f"{name} exceeds the Leptron release size limit.")
    policy = self_trust.load()
    transport = transport or releases.Transport()
    with tempfile.TemporaryDirectory(prefix="leptron-release-") as tmp:
        folder = Path(tmp)
        try:
            for kind in ("manifest", "signature"):
                name = names[kind]
                _fetch(transport, assets[name], folder / name)
            data = (folder / names["manifest"]).read_bytes()
            signature = (folder / names["signature"]).read_bytes()
            sums = authenticate_manifest(data, signature, names, policy, complete=True)
            for kind in ("archive", "installer"):
                name = names[kind]
                _fetch(transport, assets[name], folder / name)
            result = Authenticated(folder, version, names, sums, policy, data)
            result.recheck()
        except OSError as exc:
            raise ReleaseError("staging", f"Could not authenticate the staged release ({exc}).") from None
        yield result
