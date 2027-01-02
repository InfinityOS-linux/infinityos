"""Small built-in translation catalog for the updater window."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from launcher_i18n import language, messages

CATALOGS = Path(__file__).with_name('locales')


POLISH = {
    'Update InfinityUpdater and restart before upgrading Infinity OS.':
        'Przed zmianą wydania Infinity OS zaktualizuj InfinityUpdater i uruchom komputer ponownie.',
    'The available release has changed. Check the update list again.':
        'Dostępna wersja uległa zmianie. Sprawdź ponownie listę aktualizacji.',
    'System updates downloaded': 'Pobrano aktualizacje systemu',
    'Update apps': 'Aktualizuj aplikacje',
    'System': 'System',
    'Applications': 'Aplikacje',
    'Downloaded updates ({count})': 'Pobrane aktualizacje ({count})',
    'Restart to finish': 'Wymagany restart',
    'Up to date': 'System jest aktualny',
    'System update': 'Aktualizacja systemu',
    'Packages • Flatpaks • Firmware': 'Pakiety • Flatpak • Oprogramowanie sprzętowe',
    'Turn off Beta Updates and restore stable packages before upgrading Infinity OS.':
        'Przed aktualizacją Infinity OS wyłącz aktualizacje beta i przywróć stabilne pakiety.',
    'Update settings': 'Ustawienia aktualizacji',
    'Beta Updates': 'Aktualizacje beta',
    'Update settings unchanged.': 'Ustawienia aktualizacji nie zostały zmienione.',
    'Beta Updates enabled.': 'Włączono aktualizacje beta.',
    'Beta Updates disabled.': 'Wyłączono aktualizacje beta.',
    'Restart to finish the pending update first.': 'Najpierw uruchom komputer ponownie, aby dokończyć aktualizację.',
    'Turn this off again to retry restoring stable packages.': 'Wyłącz ponownie, aby ponowić próbę przywrócenia stabilnych pakietów.',
    'Get beta system packages alongside regular updates. Turn off to restore stable versions. A restart may be needed.':
        'Pobieraj pakiety beta wraz ze zwykłymi aktualizacjami. Wyłącz, aby przywrócić stabilne wersje. Może być wymagane ponowne uruchomienie.',
    'NVIDIA graphics driver mismatch':
        'Niezgodne wersje sterownika NVIDIA',
    'The desktop is using driver {loaded}, but apps need {expected}. Wait for the driver build to finish. If this message persists, check the akmods build log in /var/cache/akmods/nvidia/.':
        'Pulpit używa sterownika {loaded}, ale aplikacje wymagają wersji {expected}. Poczekaj na zakończenie budowania sterownika. Jeśli komunikat nadal się pojawia, sprawdź dziennik akmods w /var/cache/akmods/nvidia/.',
    'Driver {expected} is installed for this kernel, but {loaded} is still loaded. Save your work and restart after updates finish to restore smooth graphics.':
        'Sterownik {expected} jest zainstalowany dla tego jądra, ale nadal działa wersja {loaded}. Zapisz pracę i po zakończeniu aktualizacji uruchom komputer ponownie, aby przywrócić płynność obrazu.',
    'The same mismatch returned after restarting. The loaded driver is {loaded} and apps need {expected}. Have the startup image for kernel {kernel} checked, including the EFI copy on rEFInd systems.':
        'Po ponownym uruchomieniu nadal występuje niezgodność. Działa sterownik {loaded}, a aplikacje wymagają wersji {expected}. Sprawdź obraz startowy dla jądra {kernel}, w tym kopię na partycji EFI w systemach z rEFInd.',
    'Updates with problems ({count})': 'Aktualizacje z problemami ({count})',
    'Retry this update': 'Ponów tę aktualizację',
    'Flatpak could not verify the update plan.': 'Flatpak nie mógł zweryfikować planu aktualizacji.',
    'Flatpak installation failed.': 'Instalacja aktualizacji Flatpak nie powiodła się.',
    'Flatpak finished, but the same update is still pending. No restart is needed.':
        'Flatpak zakończył pracę, ale ta sama aktualizacja nadal oczekuje. Restart nie jest potrzebny.',
    'Authorizing': 'Autoryzacja',
    'Waiting for compatibility ({count})': 'Oczekują na zgodność ({count})',
    'These packages will be offered automatically when compatible dependencies are available.':
        'Pakiety pojawią się w dostępnych aktualizacjach, gdy będą dostępne zgodne zależności.',
    'No updates ready to install.': 'Brak aktualizacji gotowych do zainstalowania.',
    'Some packages are waiting for compatible versions.': 'Niektóre pakiety oczekują na zgodne wersje.',

    'Last system operation: {status}; backup #{snapshot}': 'Ostatnia operacja systemowa: {status}; kopia #{snapshot}',
    'Restore system and /var from Backups in the boot menu. /home is preserved.': 'System i /var możesz przywrócić przez Backups w menu rozruchowym. /home pozostaje bez zmian.',
    'History': 'Historia', 'No update history yet.': 'Brak historii aktualizacji.',
    'Failed': 'Błąd', 'Completed': 'Ukończono', 'No changes': 'Bez zmian',
    'Downloaded; restart required': 'Pobrano; wymagane ponowne uruchomienie',

    'Downloaded — installs after restart': 'Pobrano — instalacja po ponownym uruchomieniu',
    'Checking: {source}': 'Sprawdzanie: {source}',
    'System packages': 'Pakiety systemowe',
    'InfinityApps apps': 'Aplikacje InfinityApps',
    'System Flatpaks': 'Systemowe Flatpaki',
    'Your Flatpaks': 'Flatpaki użytkownika',
    'Device firmware': 'Oprogramowanie urządzeń',
    'Infinity OS releases': 'Wydania Infinity OS',
    "Firmware updated. Restart may be required.": "Oprogramowanie urządzeń zaktualizowano. Może być wymagany restart.",
    'Error details': 'Szczegóły błędu',
    'Affected RPM builds are skipped. New builds are checked automatically.':
        'Updater pomija wstrzymane wersje i automatycznie sprawdza nowsze wydania pakietów.',
    'The last offline update failed.': 'Ostatnia aktualizacja podczas rozruchu nie powiodła się.',
    'The last offline update was interrupted.': 'Ostatnia aktualizacja podczas rozruchu została przerwana.',
    'The offline clock could not be corrected. Check the date and time, then retry the update.': 'Nie udało się skorygować zegara podczas aktualizacji offline. Sprawdź datę i godzinę, a następnie ponów aktualizację.',
    'The saved RPM transaction could not be read.': 'Nie udało się odczytać zapisanej transakcji RPM.',
    'A complete Btrfs backup could not be created.': 'Nie udało się utworzyć pełnej kopii zapasowej Btrfs.',
    'DNF could not complete the system package installation.': 'DNF nie ukończył instalacji pakietów systemowych.',
    'An RPM file conflicts with a file owned by another package.': 'Plik z pakietu RPM koliduje z plikiem innego pakietu.',
    'Installed packages changed after download. InfinityUpdater can prepare a fresh transaction.':
        'Po pobraniu zmieniły się zainstalowane pakiety. InfinityUpdater może przygotować nową transakcję.',
    'Package installation finished, but update finalization failed.':
        'Instalacja pakietów dobiegła końca, ale finalizacja aktualizacji się nie powiodła.',
    'Recovery backup #{snapshot} is available in the boot menu.':
        'Kopia zapasowa nr {snapshot} jest dostępna w menu rozruchowym.',

    'Updates downloaded, restart to update.':
        'Aktualizacje pobrane, uruchom ponownie, aby zaktualizować.',
    'Infinity OS {version} prepared. Restart to back up and install.':
        'Infinity OS {version} przygotowany. Uruchom ponownie, aby wykonać kopię i zainstalować.',
    'After restart, system and /var are backed up before updating. /home is preserved.':
        'Po restarcie, przed aktualizacją, powstaje kopia systemu i /var. /home zostaje zachowany.',
    'InfinityUpdater': 'InfinityUpdater',
    'System packages · Flatpaks · Device firmware':
        'Pakiety systemowe · Flatpaki · Oprogramowanie urządzeń',
    'Check again': 'Sprawdź ponownie',
    'Updates downloaded': 'Aktualizacje pobrane',
    'Restart to install': 'Restartuj, aby zainstalować',
    'Restart to install the downloaded updates.': 'Uruchom ponownie komputer, aby zainstalować pobrane aktualizacje.',
    'Restart to update': 'Uruchom ponownie',
    'Could not restart the system.': 'Nie udało się uruchomić systemu ponownie.',
    'Install updates': 'Zainstaluj',
    'Upgrade Infinity OS': 'Zaktualizuj Infinity OS',
    'Checking for updates…': 'Sprawdzanie aktualizacji…',
    'Checking package repositories and other sources.':
        'Sprawdzanie repozytoriów pakietów i innych źródeł.',
    'No internet connection': 'Brak połączenia z internetem',
    'Connect to the internet and check again.':
        'Połącz się z internetem i sprawdź ponownie.',
    'Could not confirm whether updates are available.':
        'Nie udało się sprawdzić, czy są dostępne aktualizacje.',
    'Your system is up to date.': 'System jest aktualny.',
    'Some sources could not be checked:\n': 'Nie udało się sprawdzić niektórych źródeł:\n',
    'Last checked: ': 'Ostatnio sprawdzono: ',
    'never': 'nigdy',
    'Infinity OS {version} is available': 'Dostępna jest wersja Infinity OS {version}',
    'First install current system packages, then download and install the new release. '
    'A Btrfs recovery snapshot is created before each system transaction.':
        'Najpierw zainstaluj bieżące aktualizacje pakietów, a następnie pobierz i zainstaluj '
        'nową wersję. Przed każdą zmianą pakietów system tworzy migawkę Btrfs.',
    'This release changes the Fedora base and needs a dedicated migration path.':
        'Ta wersja zmienia bazę Fedory i wymaga osobnej procedury migracji.',
    'Some updates could not be installed.': 'Nie udało się zainstalować części aktualizacji.',
    'RPM updates waiting for compatible dependencies: {packages}':
        'Aktualizacje RPM czekają na zgodne zależności: {packages}',
    'System updates installed. Restart may be required.':
        'Zainstalowano aktualizacje systemu. Może być wymagane ponowne uruchomienie.',
    'Updates installed.': 'Zainstalowano aktualizacje.',
    'Infinity OS {version} installed. Restart to use the new release.':
        'Zainstalowano Infinity OS {version}. Uruchom komputer ponownie, aby korzystać z nowej wersji.',
}


def tr(message):
    return messages(CATALOGS, POLISH).get(message, message)


# A count label avoids embedding language-specific plural rules in the UI.
_UPDATE_LABELS = {
    'cs': 'Dostupné aktualizace', 'de': 'Verfügbare Aktualisierungen',
    'es': 'Actualizaciones disponibles', 'fr': 'Mises à jour disponibles',
    'it': 'Aggiornamenti disponibili', 'ja': '利用可能な更新',
    'nl': 'Beschikbare updates', 'pt': 'Atualizações disponíveis',
    'pt_BR': 'Atualizações disponíveis', 'sv': 'Tillgängliga uppdateringar',
    'tr': 'Kullanılabilir güncellemeler', 'uk': 'Доступні оновлення',
}


def update_count(count):
    code = language()
    if code in _UPDATE_LABELS:
        separator = {'ja': '：', 'fr': ' : '}.get(code, ': ')
        return f'{_UPDATE_LABELS[code]}{separator}{count}'
    if code != 'pl':
        return f'{count} available update' + ('' if count == 1 else 's')
    if count == 1:
        return '1 dostępna aktualizacja'
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return f'{count} dostępne aktualizacje'
    return f'{count} dostępnych aktualizacji'
