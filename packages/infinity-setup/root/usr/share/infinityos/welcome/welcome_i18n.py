"""Polish interface strings for the first-login wizard."""
from gi.repository import GLib

POLISH = {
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
    "Connect to Wi-Fi": "Połącz się z Wi-Fi",
    "Get online to add your accounts and download apps.": "Połącz się z internetem, aby dodać konta i pobrać aplikacje.",
    "Looking for networks…": "Wyszukiwanie sieci…",
    "Network changes are disabled in preview.": "W podglądzie nie można zmieniać ustawień sieci.",
    "Open Wi-Fi from the desktop menu.": "Otwórz ustawienia Wi-Fi z menu pulpitu.",
    "Could not change Wi-Fi. Check your network settings.": "Nie udało się zmienić stanu Wi-Fi. Sprawdź ustawienia sieci.",
    "No fresh scan yet. Try again in a moment.": "Brak nowych wyników. Spróbuj ponownie za chwilę.",
    "Connect": "Połącz",
    "Skip for now": "Pomiń na razie",
    "Already connected to a network.": "Połączenie z siecią jest aktywne.",
    "No Wi-Fi adapter found. You can continue offline.": "Nie wykryto karty Wi-Fi. Możesz kontynuować bez internetu.",
    "Network settings": "Ustawienia sieci",
    "Wi-Fi is disabled by a hardware switch or airplane mode.": "Wi-Fi jest wyłączone przełącznikiem sprzętowym lub przez tryb samolotowy.",
    "Wi-Fi is off. Turn it on to see nearby networks.": "Włącz Wi-Fi, aby zobaczyć dostępne sieci.",
    "No networks found.": "Nie znaleziono sieci.",
    "Join another network…": "Połącz z inną siecią…",
    "Scanning…": "Wyszukiwanie…",
    "Rescan": "Szukaj ponownie",
    "Connected": "Połączono",
    "Open": "Otwarta",
    "Use the saved connection for this network.": "Użyj zapisanych ustawień tej sieci.",
    "This network is open. Anyone nearby can join it.": "Ta sieć jest otwarta. Każdy w zasięgu może się z nią połączyć.",
    "Password": "Hasło",
    "Check the Wi-Fi password and try again.": "Sprawdź hasło Wi-Fi i spróbuj ponownie.",
    "Connecting…": "Łączenie…",
    "Could not connect. Check the password or open Network settings.": "Nie udało się połączyć. Sprawdź hasło lub otwórz ustawienia sieci.",
    "Android was removed. Select Android again before adding Google Play.":
        "Usunięto system Android. Wybierz go ponownie przed dodaniem Google Play.",
    "TV Mode is installed. Open Steam from the desktop to finish its first update.":
        "Tryb TV jest zainstalowany. Otwórz Steam na pulpicie, aby dokończyć pierwszą aktualizację.",
    "Configure installed email client": "Skonfiguruj zainstalowany program pocztowy",
    "Google Play and Google services · Installed": "Google Play i usługi Google · Zainstalowano",
    "Sign out and back in to load the updated phone controls.": "Wyloguj się i zaloguj ponownie, aby wczytać nowe elementy sterowania telefonem.",
    "The phone extension could not start. Check its status in Extensions.": "Nie udało się uruchomić rozszerzenia telefonu. Sprawdź jego stan w aplikacji Rozszerzenia.",
    "Sign out and back in to use your new Razer device permissions.": "Wyloguj się i zaloguj ponownie, aby uzyskać dostęp do urządzeń Razer.",
    "Restart and select TV Mode from the boot menu.": "Uruchom komputer ponownie i wybierz tryb TV w menu rozruchowym.",
    'Welcome to Infinity<span foreground="#B7B1F7">OS</span> {version}':
        'Witaj w Infinity<span foreground="#B7B1F7">OS</span> {version}',
    "This wizard will help you set up your desktop.": "Ten kreator pomoże Ci wszystko skonfigurować.",
    "Rules are yours to break, limits are yours to push.": "Zasady możesz łamać, a granice przesuwać.",
    "Suggestion or problem? Visit us on": "Masz pomysł lub problem? Odwiedź nas na",
    "Discord": "Discordzie",
    "Install and configure:": "Zainstaluj i skonfiguruj:",
    "Email client": "Klient poczty",
    "Email": "Poczta",
    "Evolution uses your GNOME login for {accounts}.": "Evolution użyje konta GNOME do obsługi poczty: {accounts}.",
    "Thunderbird will set up {accounts} and open so you can sign in.":
        "Thunderbird skonfiguruje pocztę dla {accounts}, a następnie otworzy okno logowania.",
    "Would install and configure": "Do instalacji i konfiguracji",
    "Configuring…": "Trwa konfiguracja…",
    "Finish sign-in in Thunderbird": "Dokończ logowanie w Thunderbirdzie",
    "Connected through GNOME": "Połączono przez konto GNOME",
    "Connect a mail account in GNOME Online Accounts first.": "Najpierw połącz konto pocztowe w ustawieniach kont online GNOME.",
    "Reconnect your mail account in GNOME Online Accounts and retry.":
        "Połącz ponownie konto pocztowe w ustawieniach kont online GNOME i spróbuj ponownie.",
    "Invalid mail server address.": "Nieprawidłowy adres serwera poczty.",
    "GNOME did not provide an Exchange server.": "GNOME nie podało serwera Exchange.",
    "GNOME did not provide both incoming and outgoing mail settings.":
        "GNOME nie podało pełnej konfiguracji poczty przychodzącej i wychodzącej.",
    "Select a default Thunderbird profile, close Thunderbird and retry.":
        "Wybierz domyślny profil Thunderbirda, zamknij program i spróbuj ponownie.",
    "Welcome could not identify a single default Thunderbird profile.":
        "Kreator nie mógł jednoznacznie określić domyślnego profilu Thunderbirda.",
    "Close Thunderbird, then retry to finish mail setup.": "Zamknij Thunderbirda i spróbuj ponownie, aby dokończyć konfigurację poczty.",
    "The installed email launcher could not be found.": "Nie znaleziono skrótu do zainstalowanego klienta poczty.",
    "The email client could not open.": "Nie udało się otworzyć klienta poczty.",
    "Which accounts would you like to connect?": "Z którymi usługami chcesz połączyć swoje konto?",
    "Choose an account to connect, or continue with Next.":
        "Wybierz konto, które chcesz połączyć, lub kliknij „Dalej”.",
    "Calendar, contacts, files": "Kalendarz, kontakty, pliki",
    "Email, calendar, contacts": "Poczta, kalendarz, kontakty",
    "Email, calendar, contacts, files": "Poczta, kalendarz, kontakty, pliki",
    "Enterprise authentication": "Uwierzytelnianie firmowe",
    "Enterprise Authentication": "Uwierzytelnianie firmowe",
    "Email Server": "Serwer poczty",
    "Calendar, Contacts and Files": "Kalendarz, kontakty i pliki",
    "Unavailable on this system": "Niedostępne w tym systemie",
    "Account connected": "Konto połączone",
    "Checking available accounts…": "Sprawdzanie dostępnych kont…",
    "GNOME Online Accounts is unavailable.": "Usługa kont online GNOME jest niedostępna.",
    "Signing in here connects a real desktop account, even in preview.":
        "Zalogowanie się połączy konto z pulpitem także w trybie podglądu.",
    "Online Accounts": "Konta online",
    "GNOME Settings is unavailable.": "Ustawienia GNOME są niedostępne.",
    "What’s on the menu today?": "Co dziś w menu?",
    "Android, Windows, or a splash of both?": "Android, Windows, a może po trochu obu?",
    "<b>InfinityOS</b> lets you mix in native Android and Windows layers - "
    "so your favorite apps run right alongside your desktop, seamlessly integrated.":
        "W <b>InfinityOS</b> możesz dodać obsługę Androida i Windowsa, "
        "aby korzystać z ulubionych aplikacji bezpośrednio na pulpicie.",
    "Add Google Play and Google services": "Dodaj Google Play i usługi Google",
    "Google services": "Usługi Google",
    "The InfinityApps system catalog is unavailable. {error}":
        "Katalog systemów InfinityApps jest niedostępny. {error}",
    "Couch mode: engaged. Grab your controller.": "Czas na kanapę. Chwyć kontroler!",
    "Add a dedicated <b>TV Mode</b> directly to your boot menu. "
    "Boot straight into a controller-friendly interface built for the big screen "
    "- ready for Steam and your favorite emulators.":
        "Dodaj <b>tryb TV</b> do menu rozruchowego. Uruchom komputer od razu w interfejsie "
        "na duży ekran i steruj nim za pomocą kontrolera. Do wyboru masz Steam i ulubione emulatory.",
    "TV mode automatically signs you in to this account.": "Tryb TV automatycznie loguje Cię na to konto.",
    "The InfinityApps TV modes are unavailable. {error}": "Tryby TV z InfinityApps są niedostępne. {error}",
    "Emulators": "Emulatory",
    "Open <tt>Emulation</tt> in your home folder.\n"
    "Put each ROM in its system’s folder under <tt>roms</tt> and BIOS files in <tt>bios</tt>.":
        "W katalogu domowym znajdziesz folder <tt>Emulation</tt>.\n"
        "W <tt>roms</tt> umieść pliki ROM w podfolderze danej konsoli lub systemu, a pliki BIOS w <tt>bios</tt>.",
    "Scan to get KDE Connect on Google Play": "Zeskanuj kod, aby pobrać KDE Connect z Google Play",
    "Phone settings could not open.": "Nie udało się otworzyć ustawień telefonu.",
    "Connect your phone": "Połącz telefon",
    "Share files and links with an Android phone or iPhone.": "Przesyłaj pliki i linki między komputerem a telefonem z Androidem lub iPhone’em.",
    "Scan to get KDE Connect on the App Store": "Zeskanuj kod, aby pobrać KDE Connect z App Store",
    "Install KDE Connect from Google Play or F-Droid.": "Zainstaluj KDE Connect z Google Play lub F-Droid.",
    "Install KDE Connect from the App Store and allow local network access.":
        "Zainstaluj KDE Connect z App Store i zezwól aplikacji na dostęp do sieci lokalnej.",
    "Connect both devices to the same local network.": "Połącz oba urządzenia z tą samą siecią lokalną.",
    "In KDE Connect, select this computer and request pairing. Accept the request on your desktop.":
        "W KDE Connect wybierz ten komputer i poproś o sparowanie. Zaakceptuj prośbę na komputerze.",
    "If GSConnect is missing from the desktop menu, sign out and back in.":
        "Jeśli w menu pulpitu nie ma GSConnect, wyloguj się i zaloguj ponownie.",
    "InfinityOS is secured by default.": "InfinityOS chroni Cię od samego początku.",
    "Linux is known for being safe. Still, it’s better to be sure - and we’ve got you covered.":
        "Linux ma opinię bezpiecznego systemu. Mimo to warto mieć pewność. My już o to zadbaliśmy.",
    "While idle, your files are automatically scanned for viruses, rootkits, cryptominers, and other threats.":
        "Gdy nie używasz komputera, system automatycznie skanuje Twoje pliki w poszukiwaniu wirusów, "
        "rootkitów, koparek kryptowalut i innych zagrożeń.",
    "The InfinityOS team believes that an operating system is inherently personal and private. "
    "Accordingly, we do not engage in user tracking, data collection, or any invasive practices.":
        "W zespole InfinityOS uważamy, że system operacyjny to z natury osobista i prywatna sprawa. "
        "Dlatego nie śledzimy użytkowników, nie zbieramy danych ani nie stosujemy praktyk "
        "naruszających prywatność.",
    "InfinityTerminal, at your service.": "InfinityTerminal do usług.",
    "Drag the top handle or hit <b>Super + T</b> to drop it in anytime.":
        "Przeciągnij górny uchwyt lub naciśnij <b>Super + T</b>, aby w każdej chwili wysunąć terminal.",
    "Supercharge your workflow with AI agents. OpenAI, Anthropic, Google, "
    "or local models. Pick your poison in <b>InfinityApps</b>.":
        "Przyspiesz pracę z agentami AI. OpenAI, Anthropic, Google, a może lokalny model? "
        "Wybierz coś dla siebie w <b>InfinityApps</b>.",
    "Plus, check out the cool built-in widgets!": "Sprawdź też nasze wbudowane widżety!",
    "Your system, your rules.": "Twój system, Twoje zasady.",
    "Head over to <b>InfinityConfig</b> to dial in your system settings, "
    "or browse <b>InfinityApps</b> to load up on awesome apps.":
        "Dostosuj ustawienia systemu w <b>InfinityConfig</b> lub zajrzyj do <b>InfinityApps</b>, "
        "aby znaleźć aplikacje dla siebie.",
    'Keep your system updated for fresh bug fixes, and hop into our '
    '<a href="{url}">Discord</a> or social channels. We’re building this together, and we need you!':
        'Aktualizuj system, aby otrzymywać najnowsze poprawki. Zajrzyj też na nasz '
        '<a href="{url}">Discord</a> lub do naszych mediów społecznościowych. '
        'Tworzymy ten system razem i liczymy na Ciebie!',
    "- Love from Poland 🇵🇱  Your friends, <b>InfinityTeam</b>.": "– Uściski z Polski 🇵🇱  Twoi przyjaciele z <b>InfinityTeam</b>.",
    "Preview complete": "Podgląd zakończony",
    "Setup complete": "Konfiguracja zakończona",
    "Review your setup": "Sprawdź swój wybór",
    "You can close the wizard.": "Możesz już zamknąć kreator.",
    "Preview mode checks your selections without installing software.":
        "W trybie podglądu możesz sprawdzić swój wybór bez instalowania oprogramowania.",
    "Apply your selected setup options.": "Zastosuj wybrane opcje konfiguracji.",
    "Finish to complete your first-run setup.": "Kliknij „Zakończ”, aby zapisać pierwszą konfigurację.",
    "No optional software selected.": "Nie wybrano dodatkowego oprogramowania.",
    "Back": "Wstecz", "Next": "Dalej", "Close": "Zamknij", "Finish": "Zakończ",
    "Install": "Zainstaluj", "Retry": "Spróbuj ponownie", "Test selections": "Sprawdź wybór",
    "Working…": "Trwa przetwarzanie…", "Selected": "Wybrano", "Installing…": "Trwa instalacja…",
    "Installed": "Zainstalowano", "Already installed": "Już zainstalowano",
    "Would install": "Do zainstalowania", "Would enable": "Do włączenia",
    "Enabling…": "Trwa włączanie…", "Enabled": "Włączono", "Already enabled": "Już włączono",
    "Installation interrupted": "Przerwano instalację",
    "Please wait for the current installation to finish.": "Poczekaj na zakończenie instalacji.",
    "Step {page} of {total}": "Krok {page} z {total}",
    "InfinityOS · Preview": "InfinityOS · Podgląd",
    "Mute music": "Wycisz muzykę", "Unmute music": "Włącz dźwięk",
    "Music unavailable: {reason}": "Muzyka jest niedostępna: {reason}",
    "The GStreamer playback plugin is unavailable.": "Wtyczka odtwarzania GStreamer jest niedostępna.",
    "{name} is unavailable on this architecture.": "{name} jest niedostępny dla tej architektury.",
    "{name} TV mode is unavailable on this architecture.": "Tryb TV ({name}) jest niedostępny dla tej architektury.",
    "WinBoat is installed, but its desktop launcher could not be found.":
        "Zainstalowano WinBoat, ale nie udało się odnaleźć jego skrótu.",
    "GNOME Shell dock settings are unavailable.": "Ustawienia doku GNOME Shell są niedostępne.",
    "GNOME could not save the selected dock icons.": "Nie udało się zapisać wybranych ikon w doku GNOME.",
    "Setup could not finish. {error}": "Nie udało się ukończyć konfiguracji. {error}",
}


def messages(languages):
    for language in languages:
        base = language.split(".")[0].split("@")[0].split("_")[0].lower()
        if base == "pl":
            return POLISH
        if base in {"en", "c", "posix"}:
            break
    return {}


_catalog = messages(GLib.get_language_names())


def tr(message):
    return _catalog.get(message, message)
