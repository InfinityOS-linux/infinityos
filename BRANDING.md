# Where InfinityOS branding lives

Use this map to adapt a distribution or trace a visual asset. The [name and logo guidance](TRADEMARKS.md) covers how the project identifies releases. The [artwork guide](ARTWORK-LICENSE.md) covers file licenses and credits.

| Surface | Source and build path |
| --- | --- |
| Project identity | [README logo](assets/infinityos-logo.svg), [desktop SVG](root/usr/share/icons/hicolor/scalable/apps/infinityos-logo.svg) and [desktop PNG](root/usr/share/icons/hicolor/256x256/apps/infinityos-logo.png). These are separate files. |
| System information and console | [config.sh](config.sh) writes OS names, logo ID, URLs and login banners. It copies the desktop PNG and background into Cockpit. |
| Panel and overview | [Scalable icons](root/usr/share/icons/hicolor/scalable/apps/) include both panel marks and the symbolic icon. The [shell RPM](packages/infinityos-shell-extensions/infinityos-shell-extensions.spec) owns these and the desktop logos. |
| Boot menu and splash | [rEFInd input artwork](assets/refind-icons/), [generated theme](root/usr/share/infinityos/refind-theme/), [GRUB template](grub-x86.cfg.iso-template) and [Plymouth frame sets](root/usr/share/plymouth/themes/infinityos/README.md). The updater also ships boot frames. |
| Sign-in and desktop | [Login logo](root/usr/share/infinityos/login-logo.svg), [backgrounds](root/usr/share/backgrounds/infinityos/) and [catalog](root/usr/share/infinityos/background-catalog.xml) ship through the wallpaper RPM. |
| Installation | [Chroma](installer/beta/) includes the welcome screen, slides and styling. [PC staging](installer/beta/pc/stage) takes the [intro logo](root/usr/share/cockpit/anaconda-webui/infinityos-installer-intro-logo.png) from the Anaconda overlay. [PC image assembly](installer/beta/pc/from-release) sets the ISO name. |
| First run and applications | [Welcome assets](packages/infinity-setup/root/usr/share/infinityos/welcome/assets/), [launcher](packages/infinity-setup/root/usr/share/infinityos/launcher.py), [system icons](docs/system-icon-artwork.md) and [icon overrides](packages/infinityos-shell-extensions/app-icons/). |
| Updates and support | [Repository settings](root/usr/share/infinityos/repos/infinityos.repo), [trust configuration](packages/infinityos-repos/), [package staging](packages/build-rpm.sh) and [ISO publication](docs/iso-publishing.md). |

A file in the image overlay can also be installed again by an RPM update. Check both paths. The website and its social previews are maintained separately. See the [fork checklist](docs/FORKING.md) for release checks.
