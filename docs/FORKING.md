# Releasing an independent distribution

You can fork, build, modify and distribute the software under its applicable licenses. This checklist helps people recognize your independent build. Local development and upstream contributions need no branding changes.

1. Choose a distinct release name and logo. Identify the maintainer, support contact and source repository on the download page. A short credit such as “Based on InfinityOS” helps users trace the upstream project.
2. Follow the [branding map](../BRANDING.md) from the boot menu through installation, sign-in, Welcome, the desktop and updates. Replace product branding in the source files and packaged copies. Review the [name and logo guidance](../TRADEMARKS.md).
3. Review visible names separately from internal identifiers. A global replacement can break package upgrades, GNOME extension UUIDs, desktop IDs and system paths. Keep copyright notices and factual credits intact.
4. Review repositories, trust keys, update feeds, download and reporting destinations. Sign your own releases with your own keys. If you reuse upstream packages, make clear which packages and support channels come from whom. Keep signature checks enabled.
5. Check [artwork terms](../ARTWORK-LICENSE.md), [component credits](../THIRD_PARTY.md) and the [redistribution checklist](REDISTRIBUTION.md). Preserve the applicable notices and provide corresponding source where required. Keep Fedora's independent-remix notice when applicable.
6. Build from a clean revision using the [packaging guide](../packages/README.md). Test a live boot, installation, first login and an update in a VM. Check the installed system after reboot for returning logos, unexpected repositories and links to the wrong support team.

To locate references for manual review, run this from the source root. The results include technical identifiers and credits that may need to stay.

```sh
git grep -IlEi 'infinity[ -]?os|infinityteam|chroma' -- config.sh InfinityOS.kiwi installer packages root scripts .github
```
