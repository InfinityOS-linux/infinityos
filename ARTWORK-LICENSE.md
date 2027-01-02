# Artwork licensing and sources

This is a guide to existing terms. It grants no new license and withdraws no permissions. The [build code license](LICENSE) alone does not identify the terms of every asset in an image.

| Material | Where to check |
| --- | --- |
| Desktop backgrounds and login artwork | The [wallpaper RPM](packages/infinityos-wallpapers/infinityos-wallpapers.spec) declares GPL-3.0-or-later. [Packaging](packages/build-rpm.sh) stages the background directory and login logo. Check individual credits and separately downloaded packs as well. |
| Desktop theme, icons and cursors | See [third-party sources](THIRD_PARTY.md) for Orchis, Kora and Bibata. InfinityIcons builds on Kora. A renamed theme can still contain upstream artwork. |
| Application icons | See [system artwork notes](docs/system-icon-artwork.md) for the generation and editing history and [InfinityApps icon sources](packages/infinity-setup/ICON_SOURCES.md) for external assets. The history describes how assets were made and does not establish exclusive rights. |
| Boot and installer graphics | See the [Plymouth source notes](root/usr/share/plymouth/themes/infinityos/README.md), [rEFInd icon credits](assets/refind-icons/README.md) and [rEFInd theme license](root/usr/share/infinityos/refind-theme/LICENSE). Check Chroma illustrations, avatars and third-party symbols individually. |
| Project logo and wordmark | See the [asset map](BRANDING.md) and [name and logo guidance](TRADEMARKS.md). A logo can appear in more than one package. Check the specific file and version you plan to use. |

For a specific file, check its own notice, the nearest license or credit file, upstream sources and the corresponding package. A package can combine several licenses. If the records disagree or are incomplete, ask the maintainers to clarify the source and terms before relying on them.

## Recording new artwork

Include a credit entry alongside the files or in [THIRD_PARTY.md](THIRD_PARTY.md). Use one entry for a set only when all items have the same origin and terms. Record the following details.

- File paths, author or project credit, source link and version or date.
- Applicable license, location of the license text and required attribution.
- Original sources, modifications, generation tools and human design work where relevant.
- Editable source or reproducible export instructions, package destination and any separate brand guidelines.

Keep private contracts, personal details and unpublished design drafts out of the public tree. Resolve uncertain permissions before shipping new assets. Preserve existing notices in source and packages.
