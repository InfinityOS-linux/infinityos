# InfinityOS translations

The installer and InfinityOS desktop apps bundle their translations for offline use.
The installer starts in the live session language. Changing the selection also
suggests a keyboard layout and time zone, which you can adjust before installing.
After installation, choose a language in GNOME Settings and sign out and back in
to refresh the desktop, Shell extensions and apps.

The [installer menu](../installer/beta/locale_data.py) offers 15 regional choices
across 13 languages. These are English (US and UK), Polish, German, French,
Spanish, Italian, Portuguese (Portugal and Brazil), Dutch, Czech, Ukrainian,
Swedish, Turkish and Japanese. The English choices share the source text.
Other regional variants generally use the base language, with a separate
catalog for Brazilian Portuguese. Missing messages fall back to English.

External tools, third-party apps and upstream GNOME components supply their own
translations. Technical diagnostics and some service messages can appear in English.

## Updating the text

| Surface | Where to edit |
| --- | --- |
| Chroma installer | Update the English and Polish source strings and `installer/beta/locales/*.json`. Shared service messages also use `pl.json`. |
| InfinityApps and Welcome | Update the Python dictionaries and `setup-locales/` under `packages/infinity-setup/root/usr/share/infinityos/`. |
| InfinityConfig | Update `config_*_i18n.py` and `config-locales/` in the config package. Shared settings also use the InfinityApps catalog. |
| InfinityUpdater | Update `updater/i18n.py` and `updater/locales/` in the updater package. |
| GNOME Shell, media controls, InfinityTerminal and updater indicator | Edit the matching domain in `packages/*/po/`. RPM builds compile these catalogs with gettext. |
| Files and Settings patches | Add custom labels in `packages/nautilus/translations/` and `packages/gnome-control-center/translations/`. Existing upstream translations take priority. |
| Shortcuts and authorization prompts | Update localized fields in the relevant `.desktop` and `.policy` files. |

Translate the whole message before substituting values. Keep placeholders,
paths, commands, extension IDs and markup intact. Use the same terms as the
surrounding GNOME controls. The new catalogs began with machine-assisted
translations and manual corrections. Native speakers should review the wording,
particularly disk erasure, encryption, security and recovery prompts.

Run the catalog checks from the repository root with gettext installed.

```sh
python3 -m unittest discover -s tests -p test_translations.py
```

On an isolated GTK test display, run the installer tests and try the Welcome
preview. Check that long labels fit and that the selected language remains
consistent through navigation and error messages.

```sh
CHROMA_TEST_DISPLAY=1 python3 -m unittest discover -s installer/beta
LANGUAGE=fr infinity-welcome --preview
LANGUAGE=pt_BR infinity-welcome --preview
```
