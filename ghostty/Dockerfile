FROM fedora:45
RUN dnf -y install gcc gcc-c++ pkgconf-pkg-config gtk4-devel libadwaita-devel gtk4-layer-shell-devel blueprint-compiler libglvnd-devel libX11-devel libXrandr-devel libXi-devel wayland-devel fontconfig-devel freetype-devel harfbuzz-devel libpng-devel zlib-devel bzip2-devel oniguruma-devel glslang-devel spirv-tools-devel git patch gettext xz tar curl-minimal && dnf clean all

# Ghostty 1.4 requires a newer Zig than the Fedora 45 package.
RUN set -eu; arch=$(uname -m); \
    case "$arch" in \
      x86_64) sha=1cbe9df9f27e6b78d14ccbca43b6703a404ef79ef1c463de901d7f088d4e2026 ;; \
      aarch64) sha=9e8d11661d4ae3bd57702a3832781e23ad151dde5798e16a5ccd503f65234ff8 ;; \
      *) exit 1 ;; \
    esac; \
    curl -fsSL --retry 3 "https://ziglang.org/download/0.17.0/zig-$arch-linux-0.17.0.tar.xz" -o /tmp/zig.tar.xz; \
    echo "$sha  /tmp/zig.tar.xz" | sha256sum --check; \
    mkdir /opt/zig; tar -xJf /tmp/zig.tar.xz -C /opt/zig --strip-components=1; rm /tmp/zig.tar.xz
ENV PATH="/opt/zig:${PATH}"
