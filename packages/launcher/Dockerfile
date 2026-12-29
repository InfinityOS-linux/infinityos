FROM rust:1.95.0-trixie
ARG BUILDER_UID
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3 python3-venv rpm desktop-file-utils binutils ca-certificates openssl \
    gcc-mingw-w64-x86-64 libfontconfig1 libwayland-client0 libxkbcommon0 libx11-6 \
    libxcursor1 libxinerama1 libxrandr2 libxi6 libgl1 libasound2t64 libpulse0 \
    libglib2.0-0t64 libnspr4 libnss3 libxcomposite1 libcups2t64 libdbus-1-3 libdrm2 \
    libegl1 libxdamage1 libxfixes3 libgbm1 libatk-bridge2.0-0t64 libgtk-3-0t64 libxss1 \
    libxcb-cursor0 libxkbcommon-x11-0 libxtst6 libxshmfence1 libvulkan1 libx11-xcb1 libxkbfile1 libopengl0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 dbus-x11 xdg-utils chromium bubblewrap
RUN rustup component add clippy rustfmt && \
    useradd --uid "$BUILDER_UID" --create-home builder && \
    install -d -o builder -g builder /work
USER builder
ENV HOME=/home/builder CARGO_HOME=/home/builder/.cargo
WORKDIR /work
