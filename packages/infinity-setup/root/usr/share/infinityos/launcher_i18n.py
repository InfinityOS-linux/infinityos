"""Small, bundled InfinityApps catalog; English is the fallback language."""

import json
import locale
import os
from functools import lru_cache
from pathlib import Path


POLISH = {
    "Secure Boot blocked the Xbox driver. If you trust this DKMS key, run the following command in Terminal and set a one-time password.\n"
    "sudo mokutil --import /var/lib/dkms/mok.pub\n"
    "Restart, choose Enroll MOK, confirm with that password, then restart and retry in InfinityApps.":
        "Secure Boot zablokował sterownik Xbox. Jeśli ufasz temu kluczowi DKMS, uruchom poniższe polecenie w terminalu i ustaw jednorazowe hasło.\n"
        "sudo mokutil --import /var/lib/dkms/mok.pub\n"
        "Uruchom komputer ponownie, wybierz Enroll MOK i potwierdź hasłem. Następnie uruchom komputer ponownie i spróbuj jeszcze raz w InfinityApps.",
    "Starting Steam": "Uruchamianie Steam",
    "Steam may be downloading updates.\nThis can take a few minutes.":
        "Steam może pobierać aktualizacje.\nMoże to potrwać kilka minut.",
    "TV Mode": "Tryb TV",
    "Local Models": "Modele lokalne",
    "Could not open InfinityConfig.": "Nie udało się otworzyć InfinityConfig.",
    "Download and manage models in InfinityConfig.": "Pobieraj modele i zarządzaj nimi w InfinityConfig.",
    "WinBoat needs Docker Engine and Compose. Setup starts Docker now and at boot, "
    "and adds your account to the docker group. This grants root-level access. "
    "Sign out and back in once to activate new permissions.":
        "WinBoat wymaga silnika Docker i wtyczki Compose. Instalator uruchomi Dockera teraz i przy każdym "
        "starcie systemu oraz doda Twoje konto do grupy docker. Daje to uprawnienia roota. "
        "Aby je aktywować, wyloguj się i zaloguj ponownie.",
    "Sign out and back in before opening WinBoat to activate Docker access.":
        "Przed uruchomieniem WinBoat wyloguj się i zaloguj ponownie, aby uzyskać dostęp do Dockera.",
    "Docker did not create its group or socket.": "Docker nie utworzył grupy lub gniazda.",
    "The Docker socket does not allow access by the docker group.": "Grupa docker nie ma dostępu do gniazda Dockera.",
    "Could not verify docker group membership.": "Nie udało się potwierdzić członkostwa w grupie docker.",
    "Set up Docker": "Skonfiguruj Dockera",
    "Set up Docker for WinBoat?": "Skonfigurować Dockera dla WinBoat?",
    "Keep Docker CE selected to install WinBoat.": "Aby zainstalować WinBoat, pozostaw zaznaczoną opcję Docker CE.",
    "Downloading…": "Pobieranie…",
    "Setting up model…": "Konfigurowanie modelu…",
    "Will download and activate": "Do pobrania i aktywacji",
    "Will activate": "Do aktywacji",
    "Will deactivate · Files stay on this device": "Do wyłączenia · Pliki pozostaną na urządzeniu",
    "Activate model": "Włącz model",
    "Deactivate model · Keep files": "Wyłącz model · Zachowaj pliki",
    "Downloading · {done} of {total} · {left} left": "Pobieranie · {done} z {total} · pozostało {left}",
    "Incomplete download.": "Pobieranie nie zostało ukończone.",
    "Model download ended before completion.": "Przerwano pobieranie modelu.",
    "NVIDIA sleep fix for Lenovo LOQ": "Naprawa uśpienia NVIDIA w laptopach Lenovo LOQ",
    "Try this if your LOQ 15ARP9 freezes or shows a black screen after waking on battery or AC power. May increase battery use. Restart after changing this setting.":
        "Wypróbuj, jeśli po wybudzeniu z zasilaniem bateryjnym lub sieciowym laptop LOQ 15ARP9 się zawiesza lub ekran pozostaje czarny. Może zwiększyć zużycie energii. Po zmianie uruchom komputer ponownie.",
    "Previous NVIDIA sleep setting": "Poprzednie ustawienie uśpienia NVIDIA",
    "Remove the older S0ix setting added by Infinity Config. This is optional and requires a restart.":
        "Usuń starsze ustawienie S0ix dodane przez Infinity Config. Ta czynność jest opcjonalna i wymaga ponownego uruchomienia komputera.",
    "Restart to finish the pending update before changing sleep settings.":
        "Przed zmianą ustawień uśpienia uruchom komputer ponownie, aby dokończyć aktualizację.",
    "Updating the boot menu…": "Aktualizowanie menu rozruchowego…",
    "Updating boot images. This may take a few minutes…": "Aktualizowanie obrazów rozruchowych. Może to potrwać kilka minut…",
    "Restart to apply the NVIDIA sleep fix.": "Uruchom komputer ponownie, aby zastosować poprawkę uśpienia NVIDIA.",
    "Restart to finish removing the NVIDIA sleep fix.": "Uruchom komputer ponownie, aby dokończyć usuwanie poprawki uśpienia NVIDIA.",
    "Administrator approval is required to change NVIDIA sleep settings.":
        "Zmiana ustawień uśpienia NVIDIA wymaga zgody administratora.",
    "Could not change NVIDIA sleep settings.": "Nie udało się zmienić ustawień uśpienia NVIDIA.",
    "NVIDIA sleep settings changed. Reopen Tweaks and try again.":
        "Ustawienia uśpienia NVIDIA uległy zmianie. Otwórz ponownie Narzędzia i spróbuj jeszcze raz.",
    "Check that InfinityOS is up to date and the boot partitions are mounted.":
        "Sprawdź, czy system InfinityOS jest aktualny, a partycje rozruchowe są zamontowane.",
    "Could not update the boot files. The previous settings were restored.":
        "Nie udało się zaktualizować plików rozruchowych. Przywrócono poprzednie ustawienia.",
    "Could not restore the boot files. Check free space on the boot partitions and repair the boot files before restarting.":
        "Nie udało się przywrócić plików rozruchowych. Sprawdź wolne miejsce na partycjach rozruchowych i napraw pliki przed ponownym uruchomieniem.",
    "NVIDIA graphics": "Grafika NVIDIA",
    "Install driver": "Zainstaluj sterownik",
    "Install the NVIDIA driver first?": "Najpierw zainstalować sterownik NVIDIA?",
    "NVIDIA graphics detected. Droidloom needs driver 555 or newer. Install the proprietary driver "
    "from RPM Fusion and rebuild the boot files? Restart afterwards and select Android again. "
    "Your app changes have not been applied.":
        "Wykryto kartę NVIDIA. Droidloom wymaga sterownika 555 lub nowszego. Zainstalować własnościowy sterownik "
        "z RPM Fusion i przebudować pliki rozruchowe? Następnie uruchom komputer ponownie i wybierz Androida. "
        "Zmiany w aplikacjach nie zostały jeszcze wprowadzone.",
    "Preparing the driver and boot files. This can take several minutes.":
        "Przygotowywanie sterownika i plików rozruchowych. To może potrwać kilka minut.",
    "Driver prepared. Restart your computer, then select Android in InfinityApps or retry desktop setup.":
        "Sterownik jest gotowy. Uruchom komputer ponownie i wybierz Androida w InfinityApps lub ponów konfigurację pulpitu.",
    "Driver setup was cancelled or failed.": "Anulowano instalację sterownika lub wystąpił błąd.",
    'Model settings apply to new sessions.': 'Ustawienia modelu będą używane w nowych sesjach.',
    'Install custom versions for native Steam and Flatpak.': 'Zainstaluj dodatkowe wersje dla natywnego Steama i Flatpaka.',
    'Some changes require administrator authentication.': 'Niektóre zmiany wymagają uwierzytelnienia administratora.',
    'Hardware': 'Sprzęt',
    'Performance': 'Wydajność',
    'Maintenance': 'Konserwacja',
    'DisplayLink driver': 'Sterownik DisplayLink',
    'HDMI-CEC synchronization': 'Synchronizacja HDMI-CEC',
    'Virtual headphone surround': 'Wirtualny dźwięk przestrzenny w słuchawkach',
    'On': 'Wł.',
    'Tools': 'Narzędzia',
    'Browse': 'Przeglądaj',
    'Library': 'Biblioteka',
    'Essentials': 'Podstawowe',
    'Windows & Android': 'Windows i Android',
    'Search results': 'Wyniki wyszukiwania',
    'No applications found': 'Nie znaleziono aplikacji',
    'Changes: {count}': 'Zmiany: {count}',
    "Touchpad": "Touchpad",
    "Pointer acceleration": "Przyspieszenie kursora",
    "Flat": "Stałe",
    "Pointer speed": "Szybkość kursora",
    "Momentum scrolling": "Przewijanie z bezwładnością",
    "Scroll distance multiplier": "Mnożnik odległości przewijania",
    "Palm rejection on Apple touchpads": "Ignorowanie dotyku dłoni na touchpadach Apple",
    "Minimum finger pressure": "Minimalny nacisk palca",
    "Minimum front-edge pressure": "Minimalny nacisk przy przedniej krawędzi",
    "Palm contact size threshold": "Próg rozmiaru kontaktu dłoni",
    "Sign out and back in to apply MacCurves changes. Palm pressure and size settings apply to compatible Apple touchpads.":
        "Wyloguj się i zaloguj ponownie, aby zastosować zmiany MacCurves. Ustawienia nacisku i rozmiaru dłoni dotyczą zgodnych touchpadów Apple.",
    "If the phone icon does not appear in the top bar, sign out and back in.":
        "Jeśli ikona telefonu nie pojawi się na górnym pasku, wyloguj się i zaloguj ponownie.",
    "Sign out and back in to load the updated phone controls.": "Wyloguj się i zaloguj ponownie, aby wczytać nowe elementy sterowania telefonem.",
    "The phone extension could not start. Check its status in Extensions.": "Nie udało się uruchomić rozszerzenia telefonu. Sprawdź jego stan w aplikacji Rozszerzenia.",
    "Sign out and back in to use your new Razer device permissions.": "Wyloguj się i zaloguj ponownie, aby uzyskać dostęp do urządzeń Razer.",
    "Restart and select TV Mode from the boot menu.": "Uruchom komputer ponownie i wybierz tryb TV w menu rozruchowym.",
    "Phone settings could not open.": "Nie udało się otworzyć ustawień telefonu.",
    "Connect your phone": "Połącz telefon",
    'Weather': 'Pogoda',
    'Appearance': 'Wygląd',
    'App grid': 'Siatka aplikacji',
    'Top bar': 'Górny pasek',
    'Pointer & scrolling': 'Kursor i przewijanie',
    'Live preview': 'Podgląd na żywo',
    'Restore category defaults': 'Przywróć domyślne w tej kategorii',
    'Icon size': 'Rozmiar ikon',
    'Columns': 'Kolumny',
    'Auto': 'Auto',
    'Grid spacing': 'Odstępy w siatce',
    'Tight': 'Małe',
    'Standard': 'Standardowe',
    'Roomy': 'Duże',
    'App names': 'Nazwy aplikacji',
    'Always': 'Zawsze',
    'On hover': 'Po najechaniu',
    'Magnification': 'Powiększenie',
    'Off': 'Wyłączone',
    'Subtle': 'Lekkie',
    'Strong': 'Duże',
    'Running indicators': 'Wskaźniki działania',
    'Dot': 'Kropka',
    'Dash': 'Kreska',
    'Bar height': 'Wysokość paska',
    'Theme': 'Z motywu',
    'Clock format': 'Format zegara',
    '12-hour': '12-godzinny',
    '24-hour': '24-godzinny',
    'Show weekday': 'Pokaż dzień tygodnia',
    'Show seconds': 'Pokaż sekundy',
    'Desktop style': 'Styl pulpitu',
    'Default': 'Domyślny',
    'Light': 'Jasny',
    'Dark': 'Ciemny',
    'Wallpaper': 'Tapeta',
    'Custom': 'Własne',
    'Decrease': 'Zmniejsz',
    'Increase': 'Zwiększ',
    'Unavailable': 'Niedostępne',
    'Grid changes take effect when V-Shell and its App Display module are enabled.': 'Aby zastosować ustawienia siatki, włącz V-Shell i jego moduł widoku aplikacji.',
    'Dock changes take effect when Dash2Dock Animated is enabled.': 'Aby zastosować ustawienia doku, włącz Dash2Dock Animated.',
    'Bar height takes effect when WACK Shell is enabled.': 'Aby zmienić wysokość paska, włącz WACK Shell.',
    'Mon': 'pon.',
    'Files': 'Pliki',
    'Calendar': 'Kalendarz',
    'Music': 'Muzyka',
    'Photos': 'Zdjęcia',
    'Maps': 'Mapy',
    'Camera': 'Aparat',
    'Calculator': 'Kalkulator',
    'Text Editor': 'Edytor tekstu',

    'Multimedia': 'Multimedia',
    'Streaming, music and video': 'Streaming, muzyka i wideo',
    'Streaming services': 'Serwisy streamingowe',
    'TV players': 'Odtwarzacze TV',
    'Systems': 'Systemy',
    'Run Windows and Android alongside InfinityOS': 'Uruchamiaj Windows i Androida obok InfinityOS',
    'Windows': 'Windows',
    'Android': 'Android',
    'Run Microsoft Windows on this machine using Winboat.': 'Uruchamiaj Microsoft Windows na tym komputerze za pomocą Winboat.',
    'Run Google Android (17) on this machine using Droidloom.': 'Uruchamiaj Google Android (17) na tym komputerze za pomocą Droidloom.',
    'Add Google Play apps and services': 'Dodaj aplikacje i usługi Google Play',
    'Add Google Play apps and services.': 'Dodaj aplikacje i usługi Google Play.',
    'Android support': 'Obsługa Androida',
    'Run Android apps as native Wayland windows. Requires Wayland, Binderfs and a supported GPU.': 'Uruchamiaj aplikacje Androida jako natywne okna Wayland. Wymaga Wayland, Binderfs i obsługiwanej karty graficznej.',
    'Add Google Play Store and Play services to Droidloom on fresh Android storage.': 'Dodaj Sklep Google Play i usługi Play do Droidloom przy świeżej pamięci Androida.',
    'Droidloom installation did not complete.': 'Instalacja Droidloom nie została ukończona.',
    'Could not apply changes': 'Nie udało się wprowadzić zmian',
    'Could not apply changes:': 'Nie udało się wprowadzić zmian:',
    'Failed selections remain queued so you can retry or uncheck them.': 'Nieudane pozycje pozostają zaznaczone — możesz ponowić próbę lub je odznaczyć.',
    'View details': 'Pokaż szczegóły',
    'Open the TV streaming app. A service account or subscription may be required.': 'Otwórz aplikację streamingową dla TV. Może wymagać konta lub subskrypcji.',
    'Watch YouTube with a TV-friendly interface.': 'Oglądaj YouTube z interfejsem dostosowanym do telewizora.',
    'Watch media from your Jellyfin server.': 'Oglądaj multimedia z serwera Jellyfin.',
    'Watch media from your Plex server with a TV interface.': 'Oglądaj multimedia z serwera Plex z interfejsem dla TV.',
    'Watch Crunchyroll with a TV-friendly interface. A subscription may be required.': 'Oglądaj Crunchyroll z interfejsem dla TV. Może wymagać subskrypcji.',
    'Install DisplayLink driver': 'Zainstaluj sterownik DisplayLink',
    'Use DisplayLink USB docks and monitors. Secure Boot may require enrolling a signing key.': 'Korzystaj ze stacji dokujących i monitorów USB DisplayLink. Secure Boot może wymagać rejestracji klucza podpisującego.',
    'Enable CEC Synchronization': 'Włącz synchronizację CEC',
    'Put a compatible TV to sleep and wake it with the computer. Requires HDMI-CEC hardware or a USB adapter.': 'Usypiaj i wybudzaj zgodny telewizor razem z komputerem. Wymaga sprzętu HDMI-CEC lub adaptera USB.',
    'Setup Virtual Headphone Surround': 'Skonfiguruj wirtualny dźwięk przestrzenny w słuchawkach',
    'Create a virtual 7.1 output for stereo headphones. Applies after signing out. Do not combine with EasyEffects or JamesDSP.': 'Utwórz wirtualne wyjście 7.1 dla słuchawek stereo. Działa po ponownym zalogowaniu. Nie łącz z EasyEffects ani JamesDSP.',
    'Applying tweak. Please wait…': 'Wprowadzanie zmian. Poczekaj…',
    'Boot menu': 'Menu rozruchowe',
    'Missing boot entries': 'Brakujące wpisy rozruchowe',
    'Find Windows and other EFI loaders on internal drives and add them to the InfinityOS boot menu. Leaves other systems and the firmware boot order unchanged.': 'Znajdź Windows i inne programy rozruchowe EFI na dyskach wewnętrznych i dodaj je do menu InfinityOS. Inne systemy i kolejność rozruchu UEFI pozostaną bez zmian.',
    'Scan and add': 'Wyszukaj i dodaj',
    'Looking for EFI loaders…': 'Wyszukiwanie programów rozruchowych EFI…',
    'Administrator approval is required to update the boot menu.': 'Aktualizacja menu rozruchowego wymaga zgody administratora.',
    'Open InfinityConfig on an installed x64 InfinityOS system.': 'Otwórz InfinityConfig w zainstalowanym systemie InfinityOS x64.',
    'Could not update the boot menu. Check the EFI partition and try again.': 'Nie udało się zaktualizować menu rozruchowego. Sprawdź partycję EFI i spróbuj ponownie.',
    'No supported EFI loaders found on internal drives. The boot menu is unchanged.': 'Nie znaleziono obsługiwanych programów rozruchowych EFI na dyskach wewnętrznych. Menu rozruchowe pozostaje bez zmian.',
    'Boot menu updated for {systems}. Restart to see the entries.': 'Zaktualizowano menu rozruchowe dla systemów {systems}. Uruchom komputer ponownie, aby zobaczyć wpisy.',
    'Optimize mirrors': 'Zoptymalizuj serwery lustrzane',
    'Optimize': 'Optymalizuj',
    'Check connections to RPM mirrors and prefer faster ones when downloading updates.': 'Sprawdź połączenia z serwerami lustrzanymi RPM i wybieraj szybsze podczas pobierania aktualizacji.',
    'Checking RPM mirrors…': 'Sprawdzanie serwerów lustrzanych RPM…',
    'No enabled RPM repositories offer a mirror list.': 'Żadne włączone repozytorium RPM nie udostępnia listy serwerów lustrzanych.',
    'RPM mirror optimization is enabled.': 'Optymalizacja serwerów lustrzanych RPM jest włączona.',
    'Wait for the current tweak to finish.': 'Poczekaj na zakończenie bieżącej konfiguracji.',
    'DisplayLink is installed. Reconnect your dock or restart the computer.': 'DisplayLink jest zainstalowany. Podłącz ponownie stację dokującą lub uruchom komputer ponownie.',
    'CEC synchronization enabled for sleep and wake.': 'Włączono synchronizację usypiania i wybudzania przez CEC.',
    'CEC synchronization disabled.': 'Wyłączono synchronizację CEC.',
    'Sign out and back in, then select Virtual Headphone Surround in Sound settings. Close EasyEffects and JamesDSP before using it.': 'Wyloguj się i zaloguj ponownie, a następnie wybierz Virtual Headphone Surround w ustawieniach dźwięku. Wcześniej zamknij EasyEffects i JamesDSP.',
    'Surround removed. Sign out and back in to finish.': 'Usunięto dźwięk przestrzenny. Wyloguj się i zaloguj ponownie, aby zakończyć.',

    "Search settings": "Szukaj ustawień", "No matching settings": "Brak pasujących ustawień",
    "Backups": "Kopie zapasowe",
    "Security": "Bezpieczeństwo",
    "Flatpak data is kept. Games and profiles are not migrated automatically.": "Dane Flatpak zostaną zachowane. Gry i profile nie są przenoszone automatycznie.",
    "Search all applications": "Szukaj we wszystkich aplikacjach",
    "All applications": "Wszystkie aplikacje",
    "Available": "Dostępne",
    "Pending changes": "Zaplanowane zmiany",
    "Matching applications: {count}": "Pasujące aplikacje: {count}",
    "Review changes": "Podsumowanie zmian",
    "To install": "Do zainstalowania", "To remove": "Do usunięcia",
    "Enable TV modes": "Włączane tryby TV", "Disable TV modes": "Wyłączane tryby TV",
    "Back": "Wróć", "Apply changes": "Zastosuj zmiany",
    "Install": "Zainstaluj", "Remove": "Usuń",
    "Enable": "Włącz", "Disable": "Wyłącz", "Cancel": "Anuluj",
    "Stop after current operation": "Zatrzymaj po bieżącej operacji",
    "Queue stopped. Remaining changes can be retried.": "Kolejka zatrzymana. Pozostałe zmiany można ponowić.",
    "Reading installed applications…": "Odczytywanie zainstalowanych aplikacji…",
    "Could not read installed applications. Retry.": "Nie udało się odczytać aplikacji. Spróbuj ponownie.",
    "Retry": "Ponów",
    "Desktop": "Pulpit",
    "Dock": "Dock",
    "Cursor, dock and scrolling": "Kursor, dock i przewijanie",
    "Scroll direction": "Kierunek przewijania",
    "With natural scrolling, content follows your scrolling motion.": "Przy przewijaniu naturalnym zawartość przesuwa się zgodnie z ruchem palców.",
    "Natural scrolling for mouse": "Przewijanie naturalne myszy",
    "Natural scrolling for touchpad": "Przewijanie naturalne touchpada",
    "Tweaks": "Narzędzia",
    "Pointer and desktop appearance": "Wskaźnik i wygląd pulpitu",
    "Size and appearance of the dock": "Rozmiar i wygląd docka",
    "System tools and diagnostics": "Narzędzia systemowe i diagnostyka",
    "MAKE IT YOURS": "DOSTOSUJ DO SIEBIE",
    "Adjust your Infinity OS desktop.": "Dostosuj pulpit Infinity OS.",
    "Close InfinityConfig": "Zamknij InfinityConfig",
    "Cursor size": "Rozmiar wskaźnika",
    "Scale the system pointer.": "Dostosuj rozmiar wskaźnika.",
    "Dock size": "Rozmiar docka",
    "Scale dock icons and their spacing.": "Dostosuj rozmiar ikon i odstępy.",
    "Extensions": "Rozszerzenia",
    "Enable or disable GNOME extensions.": "Włącz lub wyłącz rozszerzenia GNOME.",
    "System settings": "Ustawienia systemu",
    "Open GNOME system settings.": "Otwórz ustawienia GNOME.",
    "Updates": "Aktualizacje",
    "Check packages and device firmware.": "Sprawdź aktualizacje pakietów i urządzeń.",
    "Save diagnostic report": "Zapisz raport diagnostyczny",
    "Save a private report without logs or personal identifiers.": "Zapisz prywatny raport bez logów i danych identyfikujących.",
    "Changes apply immediately.": "Zmiany są stosowane od razu.",
    "Collecting system information…": "Zbieranie informacji o systemie…",
    "Restore default": "Przywróć domyślne",
    "Undo": "Cofnij",
    "Could not open {app}: {error}": "Nie udało się otworzyć {app}: {error}",
    "Could not save report: {error}": "Nie udało się zapisać raportu: {error}",
    "Saved private report: {path}": "Zapisano prywatny raport: {path}",

    "Installation complete.": "Instalacja ukończona.",
    "TV Mode is installed. Open Steam from the desktop to finish its first update.":
        "TV Mode jest zainstalowany. Otwórz Steam z pulpitu, aby dokończyć jego pierwszą aktualizację.",
    "Install the new native Epic Games Launcher Preview.": "Zainstaluj nowy, natywny Epic Games Launcher Preview.",
    "Play supported Game Pass and Microsoft Store games. Requires a purchase or subscription. ARM support is experimental.":
        "Graj w obsługiwane gry z Game Pass i Microsoft Store. Wymagany zakup lub subskrypcja. Obsługa ARM jest eksperymentalna.",
    "Downloaded models": "Pobrane modele",
    "Active custom model": "Aktywny własny model",
    "AI changed in InfinityConfig. Review your selection again.": "AI zmieniono w InfinityConfig. Sprawdź ponownie swój wybór.",
    "Downloaded; inactive": "Pobrany; nieaktywny",
    "Not downloaded": "Niepobrany",
    "Retry pending changes": "Ponów niezastosowane zmiany",
    "Install the complete CraftSuite office suite.":
        "Zainstaluj cały pakiet biurowy CraftSuite.",
    "Manage this model in InfinityConfig.": "Zarządzaj tym modelem w InfinityConfig.",
    "Assistants and command-line tools": "Asystenci i narzędzia wiersza poleceń",
    "Everyday essentials": "Niezbędne aplikacje na co dzień",
    "Games, launchers and friends": "Gry, launchery i komunikacja",
    "Tools for making things": "Narzędzia do tworzenia",
    "Documents and productivity": "Dokumenty i produktywność",
    "Build your workspace": "Przygotuj środowisko pracy",
    "System": "System", "Gaming": "Gry", "Creative": "Tworzenie",
    "Office": "Biuro", "Programming": "Programowanie", "Code": "Kod",
    "WELCOME TO INFINITY OS": "WITAJ W INFINITY OS",
    "Make it yours. Pick the apps you want, then add more anytime.":
        "Dostosuj system. Wybierz aplikacje, które chcesz zainstalować.",
    "Close": "Zamknij", "Apply": "Zastosuj",
    "Your changes install when you click Apply.":
        "Wybrane aplikacje zainstalują się po kliknięciu Zastosuj.",
    "Your changes take effect when you click Apply.":
        "Zmiany zostaną wprowadzone po kliknięciu Zastosuj.",
    "View source and releases": "Kod źródłowy i wydania",
    "Official website": "Oficjalna strona",
    "Open installer": "Otwórz instalator",
    "Opening installer in Lutris…": "Otwieranie instalatora w Lutris…",
    "Finish installation in Lutris.": "Dokończ instalację w Lutris.",
    "Could not open installer:": "Nie udało się otworzyć instalatora:",
    "Installed": "Zainstalowano", "Only available on x64 computers": "Dostępne tylko na komputerach x64",
    "Will install": "Do zainstalowania", "Will remove": "Do odinstalowania",
    "Could not install:\n": "Nie udało się zainstalować:\n",
    "Could not apply changes:\n": "Nie udało się wprowadzić zmian:\n",
    "Closing after the current operation…": "Zamykanie po zakończeniu bieżącej operacji…",
    "Installing {index}/{total}: {name}…": "Instalowanie {index}/{total}: {name}…",
    "Applying {index}/{total}: {name}…": "Wprowadzanie zmian {index}/{total}: {name}…",
    "Web browsers": "Przeglądarki internetowe", "Media players": "Odtwarzacze multimedialne",
    "Download managers": "Menedżery pobierania", "Email clients": "Klienci poczty",
    "System maintenance": "Konserwacja systemu",
    "Share files and links with an Android phone or iPhone. Install KDE Connect on your phone, connect both devices to the same local network, and accept the pairing request on your desktop.":
        "Przesyłaj pliki i linki między komputerem a telefonem z Androidem lub iPhone’em. Zainstaluj KDE Connect na telefonie, połącz oba urządzenia z tą samą siecią lokalną i zaakceptuj prośbę o sparowanie na komputerze.",
    "Device tools": "Narzędzia urządzeń", "Windows apps": "Aplikacje Windows",
    "Game launchers": "Launchery gier",
    "Selecting a TV boot entry signs in to your account automatically.":
        "Wybranie trybu TV przy starcie automatycznie loguje na Twoje konto.",
    "EmulationStation (ES-DE)": "EmulationStation (ES-DE)",
    "Steam Big Picture": "Steam Big Picture",
    "Browse your own ROMs in /emulation/roms; place BIOS files in /emulation/bios.":
        "Przeglądaj własne ROM-y w /emulation/roms; pliki BIOS umieść w /emulation/bios.",
    "Start Steam fullscreen without the GNOME desktop.":
        "Uruchamiaj Steam na pełnym ekranie bez pulpitu GNOME.",
    "Enabled": "Włączono",
    "Xbox Controller": "Kontroler Xbox", "Audio": "Dźwięk",
    "Communication": "Komunikacja", "Other": "Inne", "Image": "Obraz",
    "Video": "Wideo", "Design": "Projektowanie", "More tools": "Więcej narzędzi",
    "Development tools": "Narzędzia programistyczne", "Assistants": "Asystenci",
    "Local models": "Modele lokalne", "Active local model": "Aktywny model lokalny",
    "Local AI apps": "Lokalne aplikacje AI",
    "Office suite": "Pakiet biurowy", "Documents": "Dokumenty",
    "Browse the web and sync bookmarks with Google.":
        "Przeglądaj internet i synchronizuj zakładki z Google.",
    "Browse the web with an open-source browser.":
        "Przeglądaj internet w przeglądarce z otwartym kodem.",
    "Browse the web with tabs arranged in workspaces.":
        "Przeglądaj internet i porządkuj karty w przestrzeniach.",
    "Browse the web with a built-in sidebar.": "Przeglądaj internet z wygodnym panelem bocznym.",
    "Browse the web with tools for gaming.": "Przeglądaj internet z dodatkowymi narzędziami dla graczy.",
    "Browse the web with built-in ad blocking.": "Przeglądaj internet z wbudowanym blokowaniem reklam.",
    "Play videos, music and online streams.": "Odtwarzaj filmy, muzykę i transmisje internetowe.",
    "Listen to music and podcasts online.": "Słuchaj muzyki i podcastów w internecie.",
    "Play videos with a lightweight player.": "Odtwarzaj filmy w lekkim odtwarzaczu.",
    "Download and manage torrents.": "Pobieraj torrenty i zarządzaj nimi.",
    "Download torrents with a simple app.": "Pobieraj torrenty w prostej aplikacji.",
    "Download files from many websites.": "Pobieraj pliki z wielu stron internetowych.",
    "Manage email, calendars and contacts.": "Obsługuj pocztę, kalendarze i kontakty.",
    "Manage email, calendars and contacts in GNOME.": "Obsługuj pocztę, kalendarze i kontakty w GNOME.",
    "Read email from several accounts in one inbox.": "Czytaj pocztę z kilku kont w jednej skrzynce.",
    "Read and organize email from several accounts.": "Czytaj i porządkuj pocztę z kilku kont.",
    "See what uses disk space and remove unneeded files.":
        "Sprawdź, co zajmuje miejsce na dysku, i usuń zbędne pliki.",
    "Share screens, files and controls between devices.":
        "Udostępniaj ekrany i pliki oraz steruj innymi urządzeniami.",
    "Set up Logitech mouse buttons and sensitivity.": "Ustaw przyciski i czułość myszy Logitech.",
    "Enable and configure Razer gaming devices.": "Uruchom i skonfiguruj urządzenia Razer.",
    "Run Windows easily on this system.": "Uruchom w łatwy sposób Windowsa na tym systemie.",
    "Buy, install and play games from Steam.": "Kupuj, instaluj i uruchamiaj gry ze Steam.",
    "Could not disable Steam TV Mode; Steam was left installed.":
        "Nie udało się wyłączyć Steam TV Mode; Steam pozostał zainstalowany.",
    "Install and play games from Epic Games.": "Instaluj i uruchamiaj gry z Epic Games.",
    "Install and play Blizzard games through Lutris.":
        "Instaluj i uruchamiaj gry Blizzarda przez Lutris.",
    "Install and play games from Epic, GOG and Amazon.": "Instaluj gry z Epic, GOG i Amazon.",
    "Install and manage games from many stores.": "Instaluj gry z różnych sklepów i zarządzaj nimi.",
    "Run Windows games on Linux with Wine.": "Uruchamiaj gry z Windowsa na Linuksie przez Wine.",
    "Manage Minecraft versions and modpacks.": "Zarządzaj wersjami Minecrafta i paczkami modów.",
    "Browse and launch games using a controller.": "Przeglądaj i uruchamiaj gry za pomocą pada.",
    "Install and update tools for Windows games.": "Instaluj i aktualizuj narzędzia do gier z Windowsa.",
    "Use an Xbox controller by USB or wireless dongle.":
        "Podłącz pad Xbox przez USB lub adapter bezprzewodowy.",
    "Use an Xbox controller over Bluetooth.": "Podłącz pad Xbox przez Bluetooth.",
    "Talk with friends by voice and text.": "Rozmawiaj ze znajomymi głosowo i przez wiadomości.",
    "Use Discord with extra customization.": "Korzystaj z Discorda z dodatkowymi opcjami wyglądu.",
    "Run Windows apps in separate Wine environments.":
        "Uruchamiaj aplikacje Windows w osobnych środowiskach Wine.",
    "The image editor you already know how to use.": "Edytor obrazów, który już znasz.",
    "Vector illustration, with familiar tools and editable effects.":
        "Ilustracje wektorowe ze znajomymi narzędziami i edytowalnymi efektami.",
    "Your photos. Your pixels. Your machine.": "Twoje zdjęcia. Twoje piksele. Twój komputer.",
    "Professional video editing, rebuilt from scratch.":
        "Profesjonalny montaż wideo, zbudowany od podstaw.",
    "Motion graphics and visual effects.": "Grafika ruchoma i efekty wizualne.",
    "Page layout and publishing.": "Skład stron i publikowanie.",
    "Computer-aided drafting, with a familiar workflow.":
        "Projektowanie wspomagane komputerowo w znajomym środowisku.",
    "Interface design and prototyping.": "Projektowanie interfejsów i prototypowanie.",
    "Parametric 3D CAD, with editable sketches and solids.":
        "Parametryczne projektowanie 3D z edytowalnymi szkicami i bryłami.",
    "Build materials with node graphs.": "Twórz materiały za pomocą grafów węzłów.",
    "Paint textures on 3D models.": "Maluj tekstury na modelach 3D.",
    "Record, edit and mix your audio.": "Nagrywaj, edytuj i miksuj dźwięk.",
    "Edit photos and other images.": "Edytuj zdjęcia i inne obrazy.",
    "Paint and draw digital art.": "Maluj i rysuj cyfrowe ilustracje.",
    "Create and edit vector graphics.": "Twórz i edytuj grafikę wektorową.",
    "Create 3D models and animations.": "Twórz modele 3D i animacje.",
    "Edit videos on a timeline.": "Montuj filmy na osi czasu.",
    "Record your screen and stream video.": "Nagrywaj ekran i prowadź transmisje wideo.",
    "Record and edit audio.": "Nagrywaj i edytuj dźwięk.",
    "Write and edit code.": "Pisz i edytuj kod.",
    "See how any website, app or game works, then build your own.":
        "Zobacz, jak działa dowolna strona, aplikacja lub gra, a potem zbuduj własną.",
    "Run apps in isolated containers.": "Uruchamiaj aplikacje w odizolowanych kontenerach.",
    "Use Claude in the browser and terminal.": "Korzystaj z Claude w przeglądarce i terminalu.",
    "Install Google Antigravity desktop and the agy CLI with InfinityTerminal integration.":
        "Zainstaluj aplikację Google Antigravity i agy CLI z integracją z InfinityTerminal.",
    "Install ChatGPT desktop and Codex CLI with InfinityTerminal integration.":
        "Zainstaluj aplikację ChatGPT i Codex CLI z integracją z InfinityTerminal.",
    "Run a local AI coding assistant. Needs 10 GB of disk space.":
        "Uruchom lokalnego asystenta AI do kodu. Potrzebuje 10 GB miejsca na dysku.",
    "Run a local AI coding assistant. Needs 11 GB of disk space.":
        "Uruchom lokalnego asystenta AI do kodu. Potrzebuje 11 GB miejsca na dysku.",
    "Run a local AI coding assistant. Needs 30 GB of disk space.":
        "Uruchom lokalnego asystenta AI do kodu. Potrzebuje 30 GB miejsca na dysku.",
    "Install and run open-source AI apps on your computer.":
        "Instaluj i uruchamiaj aplikacje AI o otwartym kodzie na swoim komputerze.",
    "Create documents, spreadsheets and presentations.": "Twórz dokumenty, arkusze i prezentacje.",
    "The open-source PDF workbench.": "Otwarte narzędzie do pracy z plikami PDF.",
    "The familiar word processor, native and offline.":
        "Znany edytor tekstu, działający natywnie i bez internetu.",
    "Spreadsheets you already know how to use.": "Arkusze kalkulacyjne, które już znasz.",
    "Create slides, tell stories and present.": "Twórz slajdy, opowiadaj historie i prezentuj.",
}


LANGUAGES = frozenset("pl de fr es it pt nl cs uk sv tr ja".split())
CATALOGS = Path(__file__).with_name("setup-locales")


def language(languages=None):
    """Select the first supported message language, respecting an explicit English fallback."""
    if languages is None:
        preference = os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES")
        languages = (preference or os.environ.get("LANG") or locale.getlocale()[0] or "C").split(":")
    for value in languages:
        code = value.split(".")[0].split("@")[0].replace("-", "_").lower()
        base = code.split("_")[0]
        if base in {"en", "c", "posix"}:
            break
        if base in LANGUAGES:
            return "pt_BR" if code == "pt_br" else base
    return "en"


@lru_cache(maxsize=16)
def _load(directory, code):
    try:
        return json.loads((directory / (code + ".json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def messages(directory, polish, languages=None):
    code = language(languages)
    if code == "pl":
        return polish
    if code == "en":
        return {}
    return _load(directory, code)


def tr(message):
    return messages(CATALOGS, POLISH).get(message, message)
