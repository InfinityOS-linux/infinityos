#!/usr/bin/env bash
# Fedora 45 Copr build 11575710. Never enable the external repo on clients.
set -euo pipefail
out=${1:?Pass RPM output directory}
manifest=$(realpath "$(dirname "$0")/lact.sha256")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for arch in x86_64 aarch64; do
    name="lact-0.10.2-1.$arch.rpm"
    curl -fsSL --proto '=https' --retry 4 -o "$tmp/$name" \
        "https://download.copr.fedorainfracloud.org/results/ilyaz/LACT/fedora-45-$arch/11575710-lact/$name"
done
(cd "$tmp" && sha256sum --check --strict "$manifest")
install -m 0644 "$tmp"/*.rpm "$out/"
