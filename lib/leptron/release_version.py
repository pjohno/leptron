# SPDX-License-Identifier: MIT
# Copyright (c) 2026, Valve Corporation
# Copyright (c) 2026 The Leptron contributors
# Valve's licence notice: LICENSES/Valve-MIT.txt
"""Shared SemVer comparison for release selection and checked installation."""
import functools
import re

_IDENT = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(%s(?:\.%s)*))?" % (_IDENT, _IDENT))


@functools.total_ordering
class Version:
    """vMAJOR.MINOR.PATCH[-PRERELEASE], ordered by Semantic Versioning 2.0:
    v0.1.0-alpha < v0.1.0-alpha.2 < v0.1.0-alpha.10 < v0.1.0-beta < v0.1.0."""

    def __init__(self, tag):
        match = TAG.fullmatch(tag or "")
        if not match:
            raise ValueError("not a Lepton release version: %r" % tag)
        self.tag = tag
        self.core = tuple(int(match.group(i)) for i in (1, 2, 3))
        self.pre = tuple(match.group(4).split(".")) if match.group(4) else ()

    @property
    def is_prerelease(self):
        return bool(self.pre)

    def key(self):
        pre = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in self.pre)
        return self.core + ((0, pre) if self.pre else (1, ()),)

    def __eq__(self, other):
        return self.key() == other.key()

    def __lt__(self, other):
        return self.key() < other.key()

    def __hash__(self):
        return hash(self.key())

    def __str__(self):
        return self.tag


def parse_version(text):
    """A Version from "v0.5.0" or "0.5.0"; None if it is not one."""
    text = str(text or "")
    try:
        return Version(text if text.startswith("v") else "v" + text)
    except ValueError:
        return None
