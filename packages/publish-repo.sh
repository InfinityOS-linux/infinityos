#!/usr/bin/env bash
set -euo pipefail

rpms=${1:?Pass the directory containing built RPMs}
public=${2:?Pass the static repository output directory}
repo=$(cd "$(dirname "$0")/.." && pwd)
readarray -t release < <(python3 - "$repo/releases/stable.json" <<'PY'
import json
import re
import sys
data = json.load(open(sys.argv[1], encoding='utf-8'))
version = data['version']
fedora = data['fedora_release']
if not re.fullmatch(r'[1-9][0-9]*\.[0-9]+(?:\.[0-9]+)?', version) or type(fedora) is not int or fedora != 45:
    raise SystemExit('Invalid Infinity OS release metadata')
print(version)
print(fedora)
PY
)
[[ ${#release[@]} -eq 2 ]] || { echo 'Invalid release metadata' >&2; exit 1; }
version=${release[0]}
fedora=${release[1]}
fingerprint=0CEBC6680F0EF50BD376CBB034715734803514AC
rpm --import "$repo/root/etc/pki/rpm-gpg/RPM-GPG-KEY-infinityos"

release_dir="$public/rpm/$fedora/releases/$version"
beta="$repo/.build/beta-output"
python3 "$repo/packages/hdr/route.py" "$rpms" "$repo/.build/hdr-output" "$beta"
source_dir="$release_dir/source"
mkdir -p "$source_dir"
cp "$rpms"/{libinput,gnome-control-center,infinityos-droidloom-presenter,gamescope,sushi}-*.src.rpm "$source_dir/"
mkdir -p "$release_dir/beta/source"
for source_rpm in "$beta"/*.src.rpm; do
  [[ -f $source_rpm ]] || continue
  cp "$source_rpm" "$release_dir/beta/source/"
done
if [[ $(<"$repo/packages/hdr/channel") == stable ]]; then
  cp "$rpms"/{mutter,gnome-shell}-*.src.rpm "$source_dir/"
fi
for source_rpm in "$source_dir"/*.src.rpm "$release_dir/beta/source"/*.src.rpm; do
  [[ -f $source_rpm ]] || continue
  rpmsign --addsign --define "_gpg_name $fingerprint" "$source_rpm"
  rpm --checksig "$source_rpm" | grep -q 'digests signatures OK'
done

compgen -G "$rpms/gnome-control-center-filesystem-51.*.infinityos.*.noarch.rpm" >/dev/null || {
  echo 'Missing GNOME Settings filesystem RPM' >&2; exit 1;
}

sign_repo() {
  local dir=$1 rpmfile
  for rpmfile in "$dir"/*.rpm; do
    [[ -f $rpmfile ]] || continue
    rpmsign --addsign --define "_gpg_name $fingerprint" "$rpmfile"
    rpm --checksig "$rpmfile" | grep -q 'digests signatures OK'
  done
  index_repo "$dir"
}

index_repo() {
  local dir=$1
  createrepo_c "$dir"
  gpg --batch --yes --armor --detach-sign -o "$dir/repodata/repomd.xml.asc" \
    "$dir/repodata/repomd.xml"
  gpg --batch --verify "$dir/repodata/repomd.xml.asc" "$dir/repodata/repomd.xml"
}

(cd "$rpms" && sha256sum --check "$repo/packages/infinity-config/lact.sha256")
for arch in aarch64 x86_64; do
  dir="$public/rpm/$fedora/releases/$version/$arch"
  mkdir -p "$dir"
  # Drop the Copr signature on the verified dependency before signing it
  # with the same Infinity OS key as the rest of the stable repository.
  lact="$rpms/lact-0.10.2-1.$arch.rpm"
  cp "$lact" "$dir/"
  rpmsign --delsign "$dir/${lact##*/}"
  while IFS= read -r required; do
    compgen -G "$rpms/$required-*.noarch.rpm" >/dev/null || \
      compgen -G "$rpms/$required-*.$arch.rpm" >/dev/null || {
        echo "Missing $required RPM for $arch" >&2; exit 1;
      }
  done < "$repo/packages/source-stamped-rpms.txt"
  for required in nautilus nautilus-extensions gnome-control-center sushi; do
    compgen -G "$rpms/$required-51.*.infinityos.*.$arch.rpm" >/dev/null || {
      echo "Missing patched $required RPM for $arch" >&2; exit 1;
    }
  done
  for required in libinput libinput-utils libinput-devel libinput-test; do
    compgen -G "$rpms/$required-[0-9]*.infinityos.*.$arch.rpm" >/dev/null || {
      echo "Missing MacCurves $required RPM for $arch" >&2; exit 1;
    }
  done
  if [[ $arch == x86_64 ]]; then
    for component in beta godot; do
      launcher_rpms=("$rpms"/infinity-game-launcher-"$component"-*.x86_64.rpm)
      [[ ${#launcher_rpms[@]} == 1 && -f ${launcher_rpms[0]} ]] || {
        echo "Expected exactly one Launcher $component RPM" >&2
        exit 1
      }
      if [[ $component == beta ]]; then
        launcher_release=$(rpm -qp --qf '%{RELEASE}' "${launcher_rpms[0]}")
        [[ $launcher_release =~ ^1\.infinityos\.([1-9][0-9]*)$ ]] || exit 1
        launcher_build=${BASH_REMATCH[1]}
        launcher_version=$(rpm -qp --qf '%{VERSION}' "${launcher_rpms[0]}")
        [[ $LAUNCHER_REVISION =~ ^[0-9a-f]{40}$ ]] || exit 1
        printf '%s %s %s\n' "$launcher_build" "$LAUNCHER_REVISION" "$launcher_version" > "$dir/launcher-build"
      fi
    done
    compgen -G "$rpms/gamescope-*.x86_64.rpm" >/dev/null || {
      echo 'Missing patched gamescope RPM for x86_64' >&2; exit 1;
    }
  fi
  for rpmfile in "$rpms"/*.rpm; do
    [[ -f "$rpmfile" && "$rpmfile" != *.src.rpm && "$rpmfile" != "$lact" ]] || continue
    rpmarch=$(rpm -qp --qf '%{ARCH}' "$rpmfile")
    if [[ "$rpmarch" == noarch || "$rpmarch" == "$arch" ]]; then
      cp "$rpmfile" "$dir/"
    fi
  done
  beta_dir="$release_dir/beta/$arch"
  mkdir -p "$beta_dir"
  for rpmfile in "$beta"/*."$arch".rpm "$beta"/*.noarch.rpm; do
    [[ -f $rpmfile ]] || continue
    cp "$rpmfile" "$beta_dir/"
  done
  sign_repo "$dir"
  sign_repo "$beta_dir"

  # Clients run the old release helper before they can see the new RPMs.
  # Overlay only the signed updater on the restored 2.0 Pages copy. Never
  # overwrite the archived release or re-sign its packages.
  if [[ $version == 2.1 && $fedora == 45 ]]; then
    old="$public/rpm/45/releases/2.0/$arch"
    gpg --batch --verify "$old/repodata/repomd.xml.asc" "$old/repodata/repomd.xml"
    updater=("$dir"/infinity-updater-[0-9]*.noarch.rpm)
    [[ ${#updater[@]} == 1 && -f ${updater[0]} ]]
    for package in "$old"/*.rpm; do
      rpm --checksig "$package" | grep -q 'digests signatures OK'
    done
    cp "${updater[0]}" "$old/"
    index_repo "$old"
  fi
  if [[ $version == 1.0 ]]; then
    mkdir -p "$public/rpm/$fedora/$arch"
    cp -a "$dir/." "$public/rpm/$fedora/$arch/"
  fi
done

# InfinityConfig reads this feed for manual and scheduled YARA rule updates.
python3 - "$repo/packages/infinity-config/root/usr/share/infinityos/security/yara-rules" "$public/security" <<'PYTHON'
import hashlib
import json
from pathlib import Path
import shutil
import sys

source, output = map(Path, sys.argv[1:])
manifest = json.loads((source / 'version.json').read_text())
rules = []
for rule in sorted(source.iterdir()):
    if rule.suffix not in ('.yar', '.yara'):
        continue
    digest = hashlib.sha256(rule.read_bytes()).hexdigest()
    relative = Path('rules') / digest / rule.name
    target = output / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(rule, target)
    rules.append({'name': rule.name, 'sha256': digest,
                  'url': f'https://infinityos-linux.github.io/infinityos/security/{relative}'})
if not rules:
    raise SystemExit('The InfinityConfig YARA feed contains no rules')
manifest['rules'] = rules
(output / 'yara-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
PYTHON

install -d "$public/releases"
install -m 0644 "$repo/releases/stable.json" "$public/releases/stable.json"
gpg --batch --yes --armor --detach-sign -o "$public/releases/stable.json.asc" \
  "$public/releases/stable.json"
gpg --batch --verify "$public/releases/stable.json.asc" "$public/releases/stable.json"
cp "$repo/root/etc/pki/rpm-gpg/RPM-GPG-KEY-infinityos" "$public/RPM-GPG-KEY-infinityos"
printf 'Infinity OS RPM repository\n' > "$public/index.html"
