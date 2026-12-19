# SPDX-License-Identifier: MIT
# Copyright (c) 2026, Valve Corporation
# Copyright (c) 2026 The Leptron contributors
# Valve's licence notice: LICENSES/Valve-MIT.txt
"""OpenSSH verification shared with the standalone installer."""
import shutil
import subprocess


class ReleaseError(Exception):
    """A problem to explain; nothing was installed. `reason` is stable."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason
        self.message = message


def valid_ssh_signature(manifest, signature, keys, signer, namespace):
    """Verify a detached OpenSSH signature with the caller's trust configuration."""
    keygen = shutil.which("ssh-keygen")
    if not keygen:
        raise ReleaseError("no-ssh-keygen", "Checking a release signature needs ssh-keygen (OpenSSH). "
                           "Nothing was installed.")
    with open(str(manifest), "rb") as data:
        result = subprocess.run([keygen, "-Y", "verify", "-f", str(keys), "-I", signer,
                                 "-n", namespace, "-s", str(signature)],
                                stdin=data, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                universal_newlines=True)
    return result.returncode == 0
