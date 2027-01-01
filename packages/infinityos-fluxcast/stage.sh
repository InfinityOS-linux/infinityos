#!/usr/bin/env bash
set -euo pipefail

package_dir=$(cd "$(dirname "$0")" && pwd)
work=${1:?Pass the RPM working directory}
root=${2:?Pass the package staging root}
version=${3:?Pass the FluxCast version}
upstream="$work/upstream"
vendor="$work/vendor"
app="$root/usr/share/fluxcast"
licenses="$root/usr/share/licenses/infinityos-fluxcast"
mkdir -p "$upstream" "$vendor" "$app" "$licenses"

fetch() {
    local url=$1 checksum=$2 output=$3
    curl --fail --silent --show-error --location --retry 3 "$url" -o "$output"
    printf '%s  %s\n' "$checksum" "$output" | sha256sum --check
}

fetch 'https://codeload.github.com/IlyaP358/fluxcast/tar.gz/c79b040d7234c3265bb9c099f1d612acd74a242d' \
    41fa24a94feac962f27933348de22cf5d440ab69e98ca54051a29bbb0aff0dec "$work/fluxcast.tar.gz"
tar -xzf "$work/fluxcast.tar.gz" --strip-components=1 -C "$upstream"
patch --directory "$upstream" --strip=1 --fuzz=0 < "$package_dir/desktop-integration.patch"
cp -a "$upstream/src/." "$app/"
rm "$app/i18n/sync_translations.py"
sed -i "s/^__installed_version__ = \"dev\"/__installed_version__ = \"$version\"/" "$app/version.py"
install -m 0644 "$upstream/LICENSE" "$licenses/FluxCast-GPL-3.0"
install -Dm 0755 "$package_dir/fluxcast" "$root/usr/bin/fluxcast"

# Fedora lacks compatible versions of these pure-Python modules. Install
# them beside the application so they do not shadow system Python packages.
fetch 'https://files.pythonhosted.org/packages/d1/85/a96e21ceca5d612852d0f319a689da827f7be93b26b39faf3224d02847d1/upnpclient-2.0.3-py3-none-any.whl' \
    01b5930a16799f5ca2096b520207fa0ae85ecd2627529fc7f96a8e02c4d0e656 "$work/upnpclient.whl"
fetch 'https://files.pythonhosted.org/packages/56/ed/46dfe384d86f4dbdcbb19505bbbf39aea686a6507db9984e735544e4c6a9/pychromecast-14.1.1-py2.py3-none-any.whl' \
    c7a4f56790b3b4c3790baf7426a0ee9345a0bf082effe485b1f23eb049f1ca54 "$work/pychromecast.whl"
fetch 'https://files.pythonhosted.org/packages/5c/64/927a4b9024196a4799eba0180e0ca31568426f258a4a5c90f87a97f51d28/pystray-0.19.5-py2.py3-none-any.whl' \
    a0c2229d02cf87207297c22d86ffc57c86c227517b038c0d3c59df79295ac617 "$work/pystray.whl"
for module in upnpclient pychromecast pystray; do
    python3 -m zipfile -e "$work/$module.whl" "$vendor"
    cp -a "$vendor/$module" "$app/"
    mapfile -t module_licenses < <(find "$vendor"/"$module"-*.dist-info -type f \( -iname 'license*' -o -iname 'copying*' \))
    test "${#module_licenses[@]}" -gt 0
    for license in "${module_licenses[@]}"; do
        install -m 0644 "$license" "$licenses/$module-${license##*/}"
    done
done
