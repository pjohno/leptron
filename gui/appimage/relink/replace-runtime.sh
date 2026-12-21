#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
#
# Put a (re)built AppImage runtime in front of an existing image's SquashFS.
#
#   relink/replace-runtime.sh RUNTIME APPIMAGE OUTPUT
#
# A Type 2 AppImage is the runtime ELF file followed by the SquashFS image. The
# SquashFS starts where the runtime's ELF section header table ends.
set -eu
[ $# -eq 3 ] || { echo "usage: $0 RUNTIME APPIMAGE OUTPUT" >&2; exit 2; }
runtime=$1 image=$2 output=$3
[ ! -e "$output" ] || { echo "$output exists" >&2; exit 1; }
field() { od -An -t u"$2" -j "$1" -N "$2" "$image" | tr -d ' '; }
[ "$(od -An -c -j 0 -N 4 "$image" | tr -d ' ')" = "177ELF" ] || { echo "$image is not an AppImage" >&2; exit 1; }
offset=$(( $(field 40 8) + $(field 58 2) * $(field 60 2) ))
[ "$(od -An -c -j "$offset" -N 4 "$image" | tr -d ' ')" = "hsqs" ] || { echo "no SquashFS at offset $offset" >&2; exit 1; }
{ cat "$runtime"; tail -c +"$((offset + 1))" "$image"; } > "$output"
chmod 755 "$output"
echo "Wrote $output (SquashFS from offset $offset of $image)"
