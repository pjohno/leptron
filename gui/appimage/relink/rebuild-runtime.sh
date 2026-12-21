#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
#
# Rebuild the AppImage type2-runtime (x86_64) from this source bundle, optionally
# with a modified libfuse, following type2-runtime's own build at commit fedfad5
# (scripts/docker/Dockerfile, scripts/common/install-dependencies.sh and
# scripts/build-runtime.sh). Runs in an Alpine 3.21 container with podman or docker.
#
#   relink/rebuild-runtime.sh UPSTREAM_DIR OUT_DIR [LIBFUSE_PATCH...]
#
# UPSTREAM_DIR is the bundle's upstream/ folder. Each LIBFUSE_PATCH is applied with
# patch -p1 inside fuse-3.15.0/ after AppImage's own mount.c.diff. The result,
# OUT_DIR/runtime-x86_64, replaces the image's runtime with replace-runtime.sh.
# Alpine packages come from the Alpine 3.21 repositories at build time; the exact
# package recipes used for the published runtime are in upstream/alpine-aports/.
set -eu
[ $# -ge 2 ] || { echo "usage: $0 UPSTREAM_DIR OUT_DIR [LIBFUSE_PATCH...]" >&2; exit 2; }
upstream=$(cd "$1" && pwd)
mkdir -p "$2"
out=$(cd "$2" && pwd)
shift 2
engine=$(command -v podman || command -v docker) || { echo "podman or docker is required" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/patches"
n=0
for patch in "$@"; do
    n=$((n + 1))
    cp "$patch" "$work/patches/$n.diff"
done
commit=fedfad51acc2860b2916a1eef32ba4a500ff31ef
for file in "type2-runtime-$commit.tar.gz" fuse-3.15.0.tar.xz squashfuse-0.5.2.tar.gz; do
    cp "$upstream/$file" "$work/"
done
cat > "$work/build.sh" <<'EOF'
set -eux
apk add --no-cache bash alpine-sdk util-linux strace file autoconf automake libtool xz \
    eudev-dev gettext-dev linux-headers meson \
    zstd-dev zstd-static zlib-dev zlib-static clang musl-dev mimalloc-dev
# Build inside the container; only the results are written back to /out.
mkdir /build
cp -r /work/. /build/
cd /build
tar xzf type2-runtime-*.tar.gz
runtime=$(echo type2-runtime-*/)
prefix_map="-ffile-prefix-map=/build=."
tar xJf fuse-3.15.0.tar.xz
cd fuse-3.15.0
patch -p1 < "../$runtime/patches/libfuse/mount.c.diff"
for p in /build/patches/*.diff; do [ -e "$p" ] && patch -p1 < "$p"; done
mkdir build && cd build
# useroot=false only skips the setuid fusermount3 install, which rootless
# containers refuse; the static library the runtime links is unchanged.
CFLAGS="$prefix_map" meson setup --prefix=/usr -Duseroot=false ..
meson configure --default-library static
ninja -v install
cd /build
export CFLAGS="-ffunction-sections -fdata-sections -Os $prefix_map"
tar xzf squashfuse-0.5.2.tar.gz
cd squashfuse-0.5.2
./autogen.sh
./configure LDFLAGS="-static"
make -j"$(nproc)"
make install
/usr/bin/install -c -m 644 ./*.h /usr/local/include/squashfuse
cd "/build/$runtime/src/runtime"
unset CFLAGS
echo "https://github.com/AppImage/type2-runtime/commit/fedfad5" > version
make runtime
objcopy --only-keep-debug runtime runtime.debug
strip --strip-debug --strip-unneeded runtime
mv runtime runtime-x86_64
mv runtime.debug runtime-x86_64.debug
objcopy --add-gnu-debuglink runtime-x86_64.debug runtime-x86_64
printf 'AI\002' | dd of=runtime-x86_64 bs=1 count=3 seek=8 conv=notrunc
cp runtime-x86_64 runtime-x86_64.debug /out/
apk info -v 2>/dev/null | sort > /out/runtime-build-packages.txt
EOF
"$engine" run --rm --network=host --security-opt label=disable -v "$work:/work:ro" -v "$out:/out" docker.io/library/alpine:3.21 sh /work/build.sh
echo "Built $out/runtime-x86_64"
