"""Translations for InfinityOS Security UI and notifications."""
from pathlib import Path
from launcher_i18n import messages

CATALOGS = Path(__file__).with_name("config-locales")

POLISH = {
    'No threats detected': 'Nie wykryto zagrożeń',
    'No completed scan': 'Brak ukończonego skanowania',
    'Automatic protection': 'Automatyczna ochrona',
    'Security': 'Bezpieczeństwo',
    'Antivirus, rootkit scanning and signature updates': 'Antywirus, skanowanie rootkitów i aktualizacje baz',
    'Protection status': 'Stan ochrony',
    'Secured': 'Zabezpieczono',
    'Scanning…': 'Skanowanie…',
    'Scanning': 'Skanowanie',
    'Paused (screen unlocked)': 'Wstrzymano (ekran odblokowany)',
    'Paused': 'Wstrzymano',
    'Threat found': 'Wykryto zagrożenie',
    'Threats detected: {count}': 'Wykryte zagrożenia: {count}',
    'Last completed scan: {time}': 'Ostatnie ukończone skanowanie: {time}',
    'No completed scan yet. User files scan automatically during lock screen.':
        'Brak ukończonego skanowania. Pliki użytkownika są skanowane automatycznie na ekranie blokady.',
    'Scan automatically while the screen is locked': 'Skanuj automatycznie po zablokowaniu ekranu',
    'Runs on external power. Unlocking or unplugging pauses the scan. Completed scans are at least 24 hours apart.':
        'Skanowanie działa przy zasilaniu zewnętrznym. Odblokowanie ekranu lub odłączenie zasilania wstrzymuje skanowanie. '
        'Po zakończeniu kolejne skanowanie rozpocznie się najwcześniej za 24 godziny.',
    'Last automatic scan · {time}': 'Ostatnie automatyczne skanowanie · {time}',
    'Next eligible · {time}': 'Następne skanowanie najwcześniej · {time}',
    'Never': 'Nigdy',
    'Waiting for external power': 'Oczekiwanie na zasilanie zewnętrzne',
    'Automatic scans off': 'Automatyczne skanowanie wyłączone',
    'Due on the next eligible lock': 'Skanowanie po zablokowaniu ekranu przy zasilaniu zewnętrznym',
    'Resumes on the next eligible lock': 'Wznowienie po zablokowaniu ekranu przy zasilaniu zewnętrznym',
    'Scan incomplete': 'Skanowanie nieukończone',
    'Scanner busy or unavailable.': 'Skaner jest zajęty lub niedostępny.',
    '{engine} · {scanned} / {total} checks': '{engine} · {scanned} / {total} kontroli',
    'Automatically update ClamAV and YARA databases in background':
        'Automatycznie aktualizuj bazy ClamAV i YARA w tle',
    'ClamAV Antivirus': 'Antywirus ClamAV',
    'YARA Malware & Rootkit Rules': 'Reguły YARA (wirusy i rootkity)',
    'Database version: {version}': 'Wersja bazy: {version}',
    'Signatures: {count}': 'Sygnatury: {count}',
    'Rules loaded: {count}': 'Wczytane reguły: {count}',
    'Engine: {version}': 'Silnik: {version}',
    'Updated: {time}': 'Zaktualizowano: {time}',
    'Database not initialized yet': 'Baza nie została jeszcze zainicjowana',
    'Engine not installed': 'Silnik nie jest zainstalowany',
    'Update': 'Aktualizuj',
    'Updating…': 'Aktualizowanie…',
    'ClamAV database updated.': 'Zaktualizowano bazę ClamAV.',
    'YARA rules updated.': 'Zaktualizowano reguły YARA.',
    'Database update failed or authentication was cancelled.':
        'Aktualizacja bazy nie powiodła się lub anulowano uwierzytelnienie.',
    'On-demand scan': 'Skanowanie na żądanie',
    'Run a manual scan at any time without locking your PC.':
        'Uruchom ręczne skanowanie w dowolnym momencie bez blokowania komputera.',
    'Scanner engines:': 'Silniki skanowania:',
    'ClamAV + YARA (Recommended)': 'ClamAV + YARA (Zalecane)',
    'ClamAV only': 'Tylko ClamAV',
    'YARA only': 'Tylko YARA',
    'Scan': 'Skanuj',
    'Quick Scan': 'Szybkie skanowanie',
    'Scan Custom Directory…': 'Skanuj wybrany katalog…',
    'Scan File…': 'Skanuj plik…',
    'Select directory to scan': 'Wybierz katalog do przeskanowania',
    'Select file to scan': 'Wybierz plik do przeskanowania',
    'Pause': 'Wstrzymaj',
    'Resume': 'Wznów',
    'Cancel': 'Anuluj',
    'Preparing scan targets…': 'Przygotowywanie listy plików…',
    'Initializing ClamAV database…': 'Inicjowanie bazy ClamAV…',
    'Scanning ({percent}%)': 'Skanowanie ({percent}%)',
    '{engine}: {scanned} / {total} files': '{engine}: {scanned} / {total} plików',
    'Scan completed. No threats found ({files} files checked).':
        'Skanowanie ukończone. Nie wykryto zagrożeń (sprawdzono {files} plików).',
    'Scan completed. Threats found: {count}.':
        'Skanowanie ukończone. Wykryte zagrożenia: {count}.',
    'Scan cancelled.': 'Skanowanie anulowane.',
    'Detected threats & quarantine': 'Wykryte zagrożenia i kwarantanna',
    'No active threats or quarantined files.': 'Brak aktywnych zagrożeń i plików w kwarantannie.',
    'Quarantined': 'W kwarantannie',
    'Active threat': 'Aktywne zagrożenie',
    'Quarantine': 'Kwarantanna',
    'Restore & Allow': 'Przywróć i zezwól',
    'Delete': 'Usuń',
    'Delete permanently?': 'Usunąć trwale?',
    'This permanently removes {path}. This action cannot be undone.':
        'Spowoduje to trwałe usunięcie pliku {path}. Tej operacji nie można cofnąć.',
    'File moved to quarantine.': 'Plik został przeniesiony do kwarantanny.',
    'File restored and added to allowlist.': 'Plik został przywrócony i dodany do wyjątków.',
    'Threat entry deleted.': 'Usunięto zagrożenie.',
    'Could not complete file action: {error}': 'Nie udało się wykonać operacji na pliku: {error}',
    'Wait for the current security update or scan to finish, or cancel the scan first.':
        'Poczekaj na zakończenie aktualizacji lub skanowania, albo najpierw anuluj skanowanie.',
    'Refresh': 'Odśwież',
}


def tr(message):
    return messages(CATALOGS, POLISH).get(message, message)
