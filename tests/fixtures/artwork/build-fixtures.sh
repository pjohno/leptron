#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
# Compile the artwork fixture APKs (unsigned) from src/ with aapt2:
#   AAPT2=/path/to/aapt2 ANDROID_JAR=/path/to/android.jar sh build-fixtures.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
: "${AAPT2:?Set AAPT2}" "${ANDROID_JAR:?Set ANDROID_JAR}"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for name in png webp adaptive fallback noicon; do
    mkdir -p "$work/$name"
    if [ -d "$here/src/$name/res" ]; then
        "$AAPT2" compile --dir "$here/src/$name/res" -o "$work/$name/res.zip"
        set -- "$work/$name/res.zip"
    else
        set --
    fi
    "$AAPT2" link -o "$here/$name.apk" --manifest "$here/src/$name/AndroidManifest.xml" -I "$ANDROID_JAR" \
        --min-sdk-version 24 --target-sdk-version 34 "$@"
    echo "built $name.apk"
done
