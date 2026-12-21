# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The Leptron contributors
#
# The build environment in which Qt Core, Qt SVG, Shiboken6 and PySide6 6.11.3
# were rebuilt from this source archive and verified as drop-in replacements
# (see README.md, "Use modified Qt, PySide6 or Shiboken6 libraries"): a RHEL 9
# compatible system with GCC 11, like The Qt Company's official RHEL 9.6 build.
#
#   podman build -t leptron-qt-build -f relink/qt-build-environment.Containerfile .
#   podman run --rm -it --security-opt label=disable -v "$PWD:/w" leptron-qt-build
#
# Unpack the upstream archives on the host (7z x -snl keeps the symbolic links
# in the Qt packages). patchelf for the final RPATH step can come from the host
# or from pip.
FROM docker.io/library/almalinux:9
RUN dnf -y install dnf-plugins-core && dnf config-manager --set-enabled crb && \
    dnf -y install gcc-c++ cmake ninja-build perl python3 python3.12 python3.12-devel python3.12-pip git xz \
      mesa-libGL-devel mesa-libEGL-devel libxkbcommon-devel libxkbcommon-x11-devel glib2-devel zlib-devel \
      libzstd-devel dbus-devel fontconfig-devel freetype-devel wayland-devel libX11-devel libxcb-devel \
      xcb-util-devel xcb-util-image-devel xcb-util-keysyms-devel xcb-util-renderutil-devel xcb-util-wm-devel \
      libdrm-devel mesa-libgbm-devel clang-devel llvm-devel libxml2-devel libxslt-devel && \
    dnf clean all
