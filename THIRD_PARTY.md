# Bundled components

| Component | Source | Version | License |
| --- | --- | --- | --- |
| uBlock Origin for Firefox | [Mozilla Add-ons](https://addons.mozilla.org/firefox/addon/ublock-origin/) and [source](https://github.com/gorhill/uBlock) | Stable version recorded under `ublock_origin` in `/usr/share/infinityos/upstream-versions.json` | GPL-3.0-only, included as `LICENSE.txt` inside the XPI |
| Rosé Pine rEFInd theme | https://github.com/blackma9ick/refind | `c0bf9f7af28b258bde543eaaf39b0efea693a369`; main background, selection art and icons adapted for Infinity OS | MIT, included at `root/usr/share/infinityos/refind-theme/LICENSE` |
| Oh My Zsh | https://github.com/ohmyzsh/ohmyzsh | `632ed7fc4db05c69070e0aae261a16c0401ce89a`; runtime core and the three configured plugins | MIT, included at `root/usr/share/oh-my-zsh/LICENSE.txt` |
| Powerlevel10k and gitstatus | https://github.com/romkatv/powerlevel10k | `v1.21.0`; the architecture-specific gitstatus daemon is fetched and checksum-checked during the image build | MIT, included at `root/usr/share/oh-my-zsh/custom/themes/powerlevel10k/LICENSE` |
| IBM Plex Sans | https://github.com/IBM/plex/releases/tag/%40ibm/plex-sans%401.1.0 | `1.1.0`; 16 TTF faces from the upstream release, plus four WOFF2 faces for the installer from infinityos.eu | OFL-1.1, included at `root/usr/share/licenses/infinityos-plex-sans/LICENSE.txt` |
| Iosevka Term | https://github.com/be5invis/Iosevka/releases/tag/v34.9.1 | `34.9.1`; four TTF faces extracted from `PkgTTF-IosevkaTerm-34.9.1.zip` (SHA-256 `3bd57a66a7f1e429a131d3bc35f4d0f3a8eb722f2fe8f59f595e424bda9a33c9`) at image build | OFL-1.1, included at `root/usr/share/licenses/infinityos-iosevka/LICENSE.md` |
| Proview | https://github.com/emanuelelongo/proview/releases/tag/v1.21 | `v1.21`; upstream AppImage installed for ARM64 or x86_64 with SHA-256 verification | AGPL-3.0, included at `root/usr/share/licenses/infinityos-proview/LICENSE.txt` |
| Window Is Ready - Notification Remover | https://extensions.gnome.org/extension/1007/window-is-ready-notification-remover/ | 30, SHA-256 `9624ad5f43351ee4df7e22fdc0f0b5b5dd90a5060b45b5f780511d6031ffda8e` of the upstream ZIP | Apache-2.0, included beside the extension |
| Global Menu for GNOME | https://extensions.gnome.org/extension/10288/global-menu-for-gnome/ | 28 for GNOME 51, SHA-256 `79f29a554450473529e7e043119fe60ce5dc97a910d779564a5bfe8e0f2415f2` of the upstream ZIP; Infinity OS adapts panel positioning for WACK Shell, the clock, and InfinityTerminal | GPL-3.0, included beside the extension |
| Media Controls | https://extensions.gnome.org/extension/10373/media-controller/ | 3.6, upstream commit `d3d0cc82c60ded49646d74f06293310211a6e082`; Infinity OS keeps playing and paused media controls on the top panel, on the right by default under the UUID `media-controller@infinityos.org` | GPL-2.0-or-later, included beside the extension |
| Tiling Shell | https://extensions.gnome.org/extension/7065/tiling-shell/ | 18.0 (extension version 77), GNOME 50 ZIP SHA-256 `17ab42f990d9b55f66009f50089ca172c62d206b03d0534ac5d9b63cf44e1cd1` | GPL-3.0, included beside the extension |
| Dash2Dock Animated | https://extensions.gnome.org/extension/4994/dash2dock-animated/ | Extension version 92 for GNOME 50, ZIP SHA-256 `14db6849ba6edcb63f25032007e182d2b7d842568e9c1386587d7a08c6c53abe`; Infinity OS changes use the distinct UUID `dash2dock-animated@infinityos.org` | GPL-3.0, included beside the extension |
| Orchis Theme | https://github.com/vinceliuice/Orchis-theme | `a4c48a425e63808345e824495964bd9c2f462e04`, built as `Orchis-Purple-Dark-Compact` and `Orchis-Purple-Light-Compact` with `compact` and `macos` tweaks | GPL-3.0, included at `root/usr/share/themes/Orchis-Purple-Dark-Compact/COPYING` |
| MacCurves | https://github.com/NayamAmarshe/maccurves | Touchpad patch at `24270f952aca3faf7e8906680bda348453629ec2`, with locale-independent scroll-scale parsing, built against the Fedora libinput source RPM | AGPL-3.0, included at `packages/libinput/COPYING.maccurves` |
| GNOME Control Center | https://gitlab.gnome.org/GNOME/gnome-control-center | Fedora 51.x, rebuilt with native MacCurves controls in Mouse & Touchpad. The 50.4 UI overlays at `root/usr/share/infinityos/settings-overlays/` hide Accent Color and Support GNOME | GPL-2.0-or-later |
| GNOME Sushi | https://gitlab.gnome.org/GNOME/sushi | 51.3 on the Fedora 45 spec, audio viewer adapted for the Infinity OS Space preview | GPL-2.0-or-later with GStreamer exception, included in `packages/infinityos-shell-extensions/Sushi-COPYING` |
| Kora icon theme | https://github.com/bikass/kora | `v2.0.6` (`58ed0dd8bfda26fbff0b424c46c9bd2c43fa1527`), main `kora` variant; InfinityTerminal icon adapts `apps/scalable/terminal.svg` with the Infinity logo | GPL-3.0, extracted to `/usr/share/icons/InfinityIcons/COPYING` during image build |
| OpenLogi application icon | https://github.com/AprilNEA/OpenLogi/blob/master/crates/openlogi-desktop/icon/AppIcon.icns | Converted to PNG for InfinityApps | MIT or Apache-2.0; upstream license files at https://github.com/AprilNEA/OpenLogi |
| Desktop Icons NG (DING) | https://extensions.gnome.org/extension/2087/desktop-icons-ng-ding/ | 103 for GNOME 51, upstream ZIP SHA-256 `bf02bd17299ddac759566ccf6ef2dabb881d7cda615ca1b04a048d753fd1328`, with Infinity OS patches carried from 99 | GPL-3.0, included beside the extension |
| GPaste Shell extension | https://github.com/Keruspe/GPaste/ | Fedora 45 package `gnome-shell-extension-gpaste-51.3-1.fc45` | BSD-2-Clause, included at `vendor/gnome-shell/fedora-45/usr/share/licenses/gpaste-libs/COPYING` |
| AppIndicator Support | https://github.com/ubuntu/gnome-shell-extension-appindicator | Fedora 45 package `gnome-shell-extension-appindicator-66-1.fc45` | GPL-2.0-only, included in the Fedora snapshot |
| Blur My Shell | https://github.com/aunetx/blur-my-shell | 81 from GNOME Extensions (SHA-256 `d59eddfe41c3e9c4ef770a93299066a2e92ee65d81415eae069ba5633a0caf0a`) with InfinityOS native rendering and appearance defaults | GPL-3.0-or-later, included in the Fedora snapshot |
| Caffeine | https://github.com/eonpatapon/gnome-shell-extension-caffeine | GNOME Extensions version 61, ZIP SHA-256 `3ec59c6d1a62c26ba5c45128b084b62ef4e112fa66008768b5094df940e6a164` | GPL-2.0-only, Fedora license included in the snapshot |
| User Themes | https://gitlab.gnome.org/GNOME/gnome-shell-extensions | Fedora 45 package `gnome-shell-extension-user-theme-51.0-1.fc45` | GPL-2.0-or-later, included in the Fedora snapshot |
| V-Shell / Vertical Workspaces | https://github.com/G-dH/vertical-workspaces | 51.5 from GNOME Extensions (SHA-256 `c3c6e002d29fa408a54db754a23ce2c6f18d91db876ee6dc15a9235ffd9fefae`), with Infinity OS folder and layout fixes carried forward | GPL-3.0-only, included in the Fedora snapshot |
| Bibata Modern Ice cursor | https://github.com/ful1e5/Bibata_Cursor | `v2.0.7`, SHA-256 `a68cae60c4dc706350e194ebc91c5fe48bc7bc9d59e119555834a2a7ee5078ef` of the Linux archive | GPL-3.0, included at `root/usr/share/licenses/Bibata-Modern-Ice/LICENSE` |
| Aro (Ghostty build dependency) | https://codeberg.org/ziglang/arocc/commit/d0c8c4d9c55daa7ef6e40cf0f630a5b5e900989b | Zig source package `aro-0.0.0-JSD1QtuBNwCASyBtNF3pqTl_W3oAJQGEVyFAtrBSE_Pa` archived in `ghostty/aro-d0c8c4d9.tar.xz` | MIT and Unicode License v3, included in the archive |
| Ghostty / InfinityTerminal | https://ghostty.org/ | 1.4.0, upstream archive SHA-256 `cb188ac6c3a8278d5fd7bfef15d8c017104c87f638b5560eb38024a71ae0f005`, with Infinity OS patches at `ghostty/ghostty-1.4.0-infinity.patch` | MIT, included at `ghostty/GHOSTTY-LICENSE` |
| Gamescope | https://github.com/ValveSoftware/gamescope | 3.17.4, rebuilt on Fedora 45 from pinned upstream sources with upstream commit `e383171` reversed for NVIDIA; source hashes and patches are in `packages/gamescope/` | BSD, included in the rebuilt RPM as `LICENSE` |
| FluxCast and private Python dependencies | https://github.com/IlyaP358/fluxcast | FluxCast 0.3.3, upnpclient 2.0.3, PyChromecast 14.1.1 and pystray 0.19.5, with pinned source and dependency hashes in `packages/infinityos-fluxcast/` | GPL-3.0-or-later, MIT and LGPL-3.0-or-later, included under `/usr/share/licenses/infinityos-fluxcast/` |

Performance configuration in `root/usr/share/infinityos/performance/` is adapted from [Bazzite's desktop zram, inotify, and networking settings](https://github.com/ublue-os/bazzite/tree/main/system_files/desktop/shared) and [Nobara's disk scheduler rules](https://github.com/Nobara-Project/rpm-sources/blob/main/baseos/nobara-login/60-ioschedulers.rules). These are configuration values and short udev rules, not bundled binaries.

InfinityApps displays application icons bundled under `packages/infinity-setup/root/usr/share/infinityos/launcher-icons/`. Flatpak app icons come from the applications' Flathub metadata; Craft icons come from the corresponding [Storytold](https://github.com/storytold) repositories. OpenGamepadUI's icon comes from [its upstream repository](https://github.com/ShadowBlip/OpenGamepadUI), Docker's from [Simple Icons](https://simpleicons.org/), and the Claude and Codex icons from InfinityTerminal's existing assets. Product names and logos belong to their respective owners.

Orchis was built on Fedora 44 using `sassc` and `./install.sh -d /out -t purple -c dark -s compact --tweaks compact macos --shell 48` and the same command with `-c light`. Its complete upstream source at the pinned commit is archived at `assets/third-party/Orchis-theme-a4c48a425e63-source.tar.xz` (SHA-256 `5ac61bcba8117c339267b1f593b41716c42e668bf125eef8e07f637adfbe65f7`). The image bundles only the GNOME/GTK parts of the generated theme. The stylesheet needs a visual GNOME 51 test. The bundled User Themes extension loads the Shell theme; Fedora's `gtk-murrine-engine` provides the GTK 2 engine.

Infinity OS darkens the generated dark Orchis GTK 3, GTK 4, and GNOME Shell neutral surfaces and replaces light Shell submenus, quick-toggle menus, and overview search with dark purple variants. The original upstream source archive remains unchanged.

Kora's pinned source archive is `root/usr/share/infinityos/kora-v2.0.6.tar.gz` (SHA-256 `159bdb7a09409a12e54a71136ec8889c51b0bf7c145c8b20e3509dc1e90089bd`). The shell RPM builds InfinityIcons from this source, retaining app artwork, symbolic icons and aliases. InfinityOS replaces folder, drive and Bin artwork and adapts the system palette and document contrast. The RPM ships the GPL license and attribution beside the theme index. Image setup removes the source archive.

DING is unpacked from its pinned GNOME Extensions ZIP into `root/usr/share/gnome-shell/extensions/ding@rastersoft.com`; its GSettings schema is compiled during image setup. Bibata Modern Ice is extracted from `root/usr/share/infinityos/Bibata-Modern-Ice-v2.0.7.tar.xz` into the installed icon themes. Both are enabled only for Infinity OS profiles.

Five bundled extension snapshots and the GNOME 51 Caffeine release above are stored under `vendor/gnome-shell/fedora-45/` with their GSettings schemas and license texts. `infinityos-shell-extensions` combines them with the modified extensions under `root/usr/share/gnome-shell/extensions/`, owns their installed files, and replaces the corresponding Fedora extension subpackages. GPaste's service and UI remain Fedora packages. Updating an extension snapshot requires a new tested Infinity OS RPM; ordinary Fedora updates do not replace these extension files. Powerline Symbols fonts, Firefox, drivers, and codecs continue to follow their signed package repositories.

The bundled Flathub remote descriptor (`root/etc/flatpak/remotes.d/flathub.flatpakrepo`) and signing key come from https://flathub.org/repo/flathub.flatpakrepo (retrieved 2026-10-12; SHA-256 `3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a`). No Flathub applications are bundled.

Image builds resolve the latest stable Proview and Iosevka releases. The versions above describe the checked-in installer defaults; `/usr/share/infinityos/upstream-versions.json` in each image records the actual upstream tags, source repositories, download URLs, and checksums. Corresponding Source links for distributed images must use those recorded tags.

### Warp panel icon

`warp-symbolic.svg` is from [GNOME Warp](https://gitlab.gnome.org/World/warp),
`data/icons/app.drey.Warp-symbolic.svg`; copyright The Warp developers,
distributed under CC0-1.0 as specified by upstream `REUSE.toml`.
The Warp application is installed from its official Flathub distribution.

### Security signatures and launchers

ClamAV (`clamav`, `clamav-freshclam`, `clamav-data`) and YARA (`yara`) are installed from Fedora's signed package repositories. First-party curated YARA rootkit and malware detection rules in `packages/infinity-config/root/usr/share/infinityos/security/yara-rules/` and lock-screen shield vectors in `root/usr/share/gnome-shell/extensions/infinity-security@infinityos.org/icons/` are original Infinity OS files distributed under GPL-3.0-or-later.

## Windows and Android trademarks

Windows is a Microsoft product. Windows and the Windows logo are trademarks of the Microsoft group of companies. A Windows license is separate from InfinityOS. [Microsoft trademark guidelines](https://www.microsoft.com/en-us/legal/intellectualproperty/trademarks).

Android is a trademark of Google LLC. Google Play is also a trademark of Google LLC. The Android robot is reproduced or modified from work created and shared by Google and used according to terms described in the [Creative Commons 3.0 Attribution License](https://creativecommons.org/licenses/by/3.0/). [Android brand guidelines](https://developer.android.com/distribute/marketing-tools/brand-guidelines).

InfinityOS is an independent project. Neither Microsoft nor Google sponsors or endorses these integrations.
