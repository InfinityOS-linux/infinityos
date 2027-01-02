"""AI settings translations follow the desktop locale."""
from pathlib import Path
from launcher_i18n import messages

CATALOGS = Path(__file__).with_name("config-locales")

POLISH = {
    'New': 'Nowy',
    'Failed': 'Błąd',
    'Connecting…': 'Łączenie…',
    'Cancelling…': 'Anulowanie…',
    'Waiting to import…': 'Oczekiwanie na import…',
    'Importing…': 'Importowanie…',
    'Small contexts may not fit OpenCode instructions. Try 8192 tokens or more if supported.':
        'Instrukcje OpenCode mogą nie zmieścić się w małym kontekście. Jeśli model na to pozwala, wybierz co najmniej 8192 tokeny.',
    'Inference engine': 'Silnik AI',
    'Both engines share your models. Each keeps its own settings.':
        'Oba silniki korzystają z tych samych modeli. Każdy zachowuje własne ustawienia.',
    'Checking the engine…': 'Sprawdzanie silnika…',
    'Engine changed. Open tabs keep their current engine.': 'Zmieniono silnik. Otwarte karty nadal używają poprzedniego silnika.',
    'Install llama.cpp support?': 'Zainstalować obsługę llama.cpp?',
    'Update the Ollama runtime to get llama-server. This may restart Ollama and requires administrator approval.':
        'Zaktualizuj Ollama, aby zainstalować llama-server. Może to ponownie uruchomić usługę Ollama. Wymagana jest zgoda administratora.',
    'Update runtime': 'Aktualizuj',
    'Updating the local runtime…': 'Aktualizowanie środowiska lokalnego…',
    'Could not load this model with llama.cpp. Check memory and model compatibility.':
        'Nie udało się wczytać modelu w llama.cpp. Sprawdź dostępną pamięć i zgodność modelu.',
    'llama.cpp needs a readable single-file text GGUF. Choose another model or use Ollama.':
        'llama.cpp wymaga dostępu do modelu tekstowego w jednym pliku GGUF. Wybierz inny model lub użyj Ollama.',
    'llama-server is missing. Update the local runtime or install llama-server.':
        'Brak llama-server. Zaktualizuj środowisko lokalne lub zainstaluj llama-server.',
    'Hardware': 'Sprzęt',
    'CPU threads (0 = automatic)': 'Wątki CPU (0 = automatycznie)',
    'GPU offload': 'Przeniesienie obliczeń na GPU',
    'Automatic': 'Automatycznie',
    'CPU only': 'Tylko CPU',
    'All layers': 'Wszystkie warstwy',
    'llama.cpp uses the GGUF chat template. GPU support depends on the installed runtime.':
        'llama.cpp używa szablonu czatu z pliku GGUF. Obsługa GPU zależy od zainstalowanego środowiska.',
    'OpenCode permissions': 'Uprawnienia OpenCode',
    'Choose what OpenCode can do in new local AI tabs.': 'Określ, co może robić OpenCode w nowych kartach lokalnej AI.',
    'Manage': 'Zarządzaj',
    'Saved rules apply to all local models, including new EDIT tabs.':
        'Zapisane reguły dotyczą wszystkich lokalnych modeli, również w nowych kartach EDIT.',
    'Edit files': 'Edycja plików',
    'Run shell commands': 'Uruchamianie poleceń powłoki',
    'Access folders outside the project': 'Dostęp do katalogów poza projektem',
    'Fetch web pages': 'Pobieranie stron internetowych',
    'Search the web': 'Wyszukiwanie w internecie',
    'Ask': 'Pytaj', 'Allow': 'Zezwól', 'Deny': 'Zabroń',
    'Shell commands can change files and access the network independently of other tool permissions.':
        'Polecenia powłoki mogą zmieniać pliki i korzystać z sieci niezależnie od uprawnień pozostałych narzędzi.',
    'Ask for everything': 'Pytaj o wszystko',
    'Save permissions': 'Zapisz uprawnienia',
    'Could not open this model in InfinityTerminal. Check the engine and OpenCode.':
        'Nie udało się otworzyć modelu w InfinityTerminal. Sprawdź silnik i OpenCode.',
    'Model storage changed. Your active model and settings are unchanged.':
        'Zmieniono katalog modeli. Aktywny model i ustawienia pozostają bez zmian.',
    'Could not change storage. Check disk space, folder permissions and Ollama.':
        'Nie udało się zmienić katalogu. Sprawdź miejsce na dysku, uprawnienia do katalogu i usługę Ollama.',
    'Choose a download folder': 'Wybierz folder pobierania',
    'Choose a writable local folder.': 'Wybierz lokalny folder z prawem zapisu.',
    'Folder saved. Paused downloads keep their original folder.': 'Zapisano folder. Wstrzymane pobieranie będzie kontynuowane w pierwotnym folderze.',
    'Reset': 'Przywróć',
    'Keep GGUF files after import.': 'Pliki GGUF zostaną zachowane po imporcie.',
    'Temporary cache. Files are cleared after import.': 'Pamięć podręczna. Pliki są usuwane po imporcie.',
    'Download folder': 'Folder pobierania',
    'Download folder unavailable. Reconnect the drive or choose another folder.': 'Folder pobierania jest niedostępny. Podłącz dysk lub wybierz inny folder.',
    'Download cancelled.': 'Anulowano pobieranie.',
    'Featured models': 'Wybrane modele',
    'Above device memory estimate': 'Może zabraknąć pamięci',
    '{time} left': 'Pozostało {time}',
    'Local models': 'Modele lokalne',
    'Online models': 'Modele online',
    'Install Codex or Claude in InfinityApps to manage online models here.':
        'Zainstaluj Codex lub Claude w InfinityApps, aby zarządzać tutaj modelami online.',
    'Open InfinityApps': 'Otwórz InfinityApps',
    'Could not open InfinityApps.': 'Nie udało się otworzyć InfinityApps.',
    'Could not check installed providers.': 'Nie udało się sprawdzić zainstalowanych dostawców.',
    'My Models': 'Moje modele',
    'Download Center': 'Centrum pobierania',
    'Active model': 'Aktywny model',
    'Other downloads': 'Pozostałe modele',
    'Downloads': 'Pobrane modele',
    'Settings': 'Ustawienia',
    'Open in Terminal': 'Otwórz w terminalu',
    'Find a model': 'Znajdź model',
    'No active model': 'Brak aktywnego modelu',
    'Choose a download to use in InfinityTerminal.': 'Wybierz pobrany model do użycia w InfinityTerminal.',
    'Ollama is unavailable. Start the service to see your downloads.': 'Ollama jest niedostępna. Uruchom usługę, by wyświetlić modele.',
    'Repair': 'Napraw',
    'The selected model is missing. Choose another or deactivate it.': 'Brak wybranego modelu. Wybierz inny lub wyłącz ten model.',
    'Set active': 'Aktywuj',
    'Deactivate': 'Wyłącz',
    'Launcher': 'Uruchamianie',
    'Pin Infinity AI in InfinityTerminal': 'Przypnij Infinity AI w InfinityTerminal',
    'Start the active model in a pinned tab in new windows.': 'Uruchamiaj aktywny model w przypiętej karcie w nowych oknach.',
    'Change…': 'Zmień…',
    'Could not save launcher settings.': 'Nie udało się zapisać ustawień uruchamiania.',
    'Deactivated. Downloaded files are kept.': 'Wyłączono. Pobrane pliki zostały zachowane.',
    'Could not start this model. Check the engine and OpenCode.': 'Nie udało się uruchomić modelu. Sprawdź silnik i OpenCode.',
    'Remove {name}?': 'Usunąć {name}?',
    'This removes the model and its saved variants from Ollama for all users.': 'Model i jego zapisane warianty zostaną usunięte z Ollama dla wszystkich użytkowników.',
    'Model removed.': 'Usunięto model.',
    'Could not remove this model. Close sessions using it and try again.': 'Nie udało się usunąć modelu. Zamknij korzystające z niego sesje i spróbuj ponownie.',
    'Imported. Select Set active to use it.': 'Zaimportowano. Wybierz „Aktywuj”, aby użyć modelu.',
    'Pause': 'Wstrzymaj', 'Pausing…': 'Wstrzymywanie…',
    'Paused. You can resume this download later.': 'Wstrzymano. Możesz wznowić pobieranie później.',
    'Not enough free disk space.': 'Za mało wolnego miejsca na dysku.',
    'Resume': 'Wznów', 'Discard': 'Odrzuć',
    'Search Hugging Face': 'Szukaj w Hugging Face', 'Search': 'Szukaj',
    'Memory estimates depend on context size.': 'Zapotrzebowanie na pamięć zależy od rozmiaru kontekstu.',
    'Could not reach Hugging Face. Check your connection and try again.': 'Brak połączenia z Hugging Face. Sprawdź połączenie i spróbuj ponownie.',
    'Hugging Face results': 'Wyniki z Hugging Face', 'Recommended': 'Polecane',
    'No public GGUF models found.': 'Nie znaleziono publicznych modeli GGUF.',
    'View files': 'Pokaż pliki',
    'First use sets up Ollama and OpenCode. Administrator authentication may be required.': 'Przy pierwszym użyciu zostaną skonfigurowane Ollama i OpenCode. Mogą być wymagane uprawnienia administratora.',
    'Back': 'Wstecz',
    'No supported single-file GGUF downloads.': 'Brak obsługiwanych modeli GGUF w jednym pliku.',
    'Ollama must support the model architecture. Allow space for both the download and import.': 'Ollama musi obsługiwać architekturę modelu. Zapewnij miejsce na pobranie i import.',
    'Recommended for this device': 'Zalecane dla tego urządzenia',
    'Downloaded': 'Pobrano', 'Download': 'Pobierz',
    'Verifying…': 'Weryfikowanie…',
    'Importing into Ollama…': 'Importowanie do Ollama…',
    'Download or import failed. Check your connection and Ollama compatibility.': 'Pobieranie lub import nie powiodły się. Sprawdź połączenie i zgodność z Ollama.',
    'Filesystem access':
        'Dostęp do systemu plików',
    'Add folder…':
        'Dodaj folder…',
    'Choose a folder or mounted drive for Codex':
        'Wybierz folder lub zamontowany dysk dla Codexa',
    'Allow Codex to edit files in these folders and their subfolders.':
        'Pozwól Codexowi edytować pliki w tych folderach i ich podfolderach.',
    'No additional folders.':
        'Brak dodatkowych folderów.',
    'Remove':
        'Usuń',
    'Unavailable or read-only':
        'Niedostępny lub tylko do odczytu',
    'Choose a writable folder other than /.':
        'Wybierz folder z prawem zapisu inny niż /.',
    'Restarting InfinityTerminal closes all tabs and stops running commands.':
        'Ponowne uruchomienie InfinityTerminal zamknie wszystkie karty i przerwie wykonywane polecenia.',
    'Save and restart InfinityTerminal':
        'Zapisz i uruchom ponownie InfinityTerminal',
    'Saved. The Codex tab loaded the folder settings.':
        'Zapisano. Karta Codexa wczytała ustawienia folderów.',
    'Saved. Could not confirm that Codex restarted. Try again.':
        'Zapisano. Nie udało się potwierdzić ponownego uruchomienia Codexa. Spróbuj ponownie.',
    'Could not read Codex folder settings.':
        'Nie udało się odczytać ustawień folderów Codexa.',
    'Could not save Codex folder settings.':
        'Nie udało się zapisać ustawień folderów Codexa.',
    'Unsaved changes.':
        'Niezapisane zmiany.',
    '1 day': '1 dzień',
    'Check usage and choose how your models run.': 'Sprawdzaj zużycie i dostosuj działanie modeli.',
    'Accounts': 'Konta',
    '{n} days': '{n} dni',
    '{n} h': '{n} godz.',
    '{n} min': '{n} min',
    'Primary limit': 'Limit główny',
    'Secondary limit': 'Limit dodatkowy',
    '{left}% remaining': 'Pozostało {left}%',
    'Active model · {model}': 'Aktywny model · {model}',
    'Free space: {size:.1f} GiB': 'Wolne miejsce: {size:.1f} GiB',
    'Server reachable. Memory use grows with context size and model architecture; the model name is not a RAM guarantee.': 'Serwer odpowiada. Zużycie pamięci zależy od kontekstu i architektury modelu; nazwa modelu nie gwarantuje wymagań RAM.',
    'Context budget: {factor:.1f}× 4096 tokens. Actual RAM use depends on the model and cache.': 'Budżet kontekstu: {factor:.1f}× 4096 tokenów. Rzeczywiste zużycie RAM zależy od modelu i cache.',

    'Wait for the current AI operation to finish.': 'Poczekaj na zakończenie bieżącej operacji AI.',
    'Accounts and local models': 'Konta i modele lokalne',
    'Downloaded models are available. Apply settings to select one.':
        'Pobrane modele są dostępne. Zastosuj ustawienia, aby wybrać model.',
    'Refresh': 'Odśwież', 'Sign in': 'Zaloguj', 'Sign out': 'Wyloguj',
    'Provider usage': 'Zużycie u dostawcy', 'Not signed in': 'Nie zalogowano',
    'Signed in as: {account}': 'Zalogowano jako: {account}',
    'Plan: {plan}': 'Plan: {plan}', 'Loading…': 'Wczytywanie…',
    'Status unavailable. Check the connection and refresh.': 'Status niedostępny. Sprawdź połączenie i odśwież.',
    'Usage unavailable through the provider CLI.': 'Dane o zużyciu niedostępne przez aplikację dostawcy.',
    '{name}: {left}% remaining ({minutes} min window)': '{name}: pozostało {left}% (okno {minutes} min)',
    'Resets: {time}': 'Odnowienie: {time}', 'Credits: {balance}': 'Kredyty: {balance}',
    'Unlimited credits': 'Kredyty bez limitu', 'Total tokens used: {tokens}': 'Łącznie zużyte tokeny: {tokens}',
    'Local model': 'Model lokalny', 'Model': 'Model', 'Context (tokens)': 'Kontekst (tokeny)',
    'Maximum response (tokens)': 'Maksymalna odpowiedź (tokeny)', 'Temperature': 'Temperatura',
    'Apply model settings': 'Zastosuj ustawienia modelu', 'Import GGUF…': 'Importuj GGUF…',
    'Choose a GGUF model': 'Wybierz model GGUF', 'Choose': 'Wybierz', 'Cancel': 'Anuluj',
    'Model storage': 'Katalog modeli', 'Copy models to another folder…': 'Skopiuj modele do innego katalogu…',
    'Choose an empty folder accessible to the Ollama service.': 'Wybierz pusty katalog dostępny dla usługi Ollama.',
    'Finish any prompts first. Copying all models restarts Ollama and interrupts requests. The originals are kept. Administrator authentication is required.':
        'Poczekaj na zakończenie odpowiedzi. Kopiowanie modeli wymaga ponownego uruchomienia usługi Ollama i przerywa zapytania. Oryginały zostają zachowane. Wymagane jest uwierzytelnienie administratora.',
    'Working…': 'Trwa operacja…', 'Saved. New settings apply to new AI sessions.': 'Zapisano. Nowe ustawienia dotyczą nowych sesji AI.',
    'Operation failed. Check the provider or local service and try again.': 'Operacja nie powiodła się. Sprawdź dostawcę lub usługę lokalną i spróbuj ponownie.',
    'Storage unavailable': 'Katalog niedostępny',
    'Response length must not exceed context size.': 'Długość odpowiedzi nie może przekraczać rozmiaru kontekstu.',
    'Sign out of {provider}?': 'Wylogować z {provider}?',
    'Other sessions using this account may also be signed out.': 'Inne sesje korzystające z tego konta mogą również zostać wylogowane.',
    'Choose model in terminal': 'Wybierz model w terminalu',
    'Use /model in the provider terminal to select its model.': 'Użyj /model w terminalu dostawcy, aby wybrać jego model.',
}


def tr(message):
    return messages(CATALOGS, POLISH).get(message, message)
