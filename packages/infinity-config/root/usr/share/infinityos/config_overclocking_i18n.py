"""GPU controls."""
from pathlib import Path
from launcher_i18n import messages

CATALOGS = Path(__file__).with_name("config-locales")

POLISH = {
    'Overclocking': 'Podkręcanie',
    'Finish the GPU trial before leaving.': 'Zakończ próbę ustawień GPU przed wyjściem.',
    'Tuning requires LACT 0.10.2.': 'Zmiana ustawień wymaga LACT 0.10.2.',
    'Turn off automatic profile switching in LACT to edit.': 'Wyłącz automatyczną zmianę profili w LACT, aby edytować.',
    'Enable AMD Overdrive in LACT and restart to unlock clock and voltage controls.':
        'Włącz AMD Overdrive w LACT i uruchom komputer ponownie, aby zmieniać zegary i napięcie.',
    'No supported tuning controls for this GPU and driver.': 'Ten układ GPU i sterownik nie udostępniają ustawień.',
    'Reset the GPU offset to edit the voltage curve.': 'Wyzeruj przesunięcie zegara GPU, aby edytować krzywą napięcia.',
    'This driver does not expose an editable voltage curve.': 'Sterownik nie udostępnia edycji krzywej napięcia.',
    'Voltage offset': 'Przesunięcie napięcia', 'GPU clock offset': 'Przesunięcie GPU',
    'Max GPU clock': 'Maks. zegar GPU', 'Max VRAM clock': 'Maks. zegar VRAM',
    'GPU clock offset (P0)': 'Przesunięcie GPU (P0)', 'VRAM clock offset (P0)': 'Przesunięcie VRAM (P0)',
    'Power limit': 'Limit mocy', 'LACT declined the request': 'LACT odrzucił żądanie',
    'Check the driver and any pending change in LACT.': 'Sprawdź sterownik i oczekujące zmiany w LACT.',
    'Check GPU settings': 'Sprawdź ustawienia GPU',
    'The profile changed or the result is uncertain. Check LACT before retrying.':
        'Profil się zmienił lub wynik jest nieznany. Przed kolejną próbą sprawdź stan w LACT.',
    'Access denied': 'Brak dostępu',
    'Ask your administrator for access to the LACT socket.': 'Poproś administratora o dostęp do gniazda LACT.',
    'LACT is offline': 'Usługa LACT nie działa',
    'Install system updates, then start lactd.service or restart your computer.':
        'Zainstaluj aktualizacje systemu, a następnie włącz lactd.service lub uruchom komputer ponownie.',
    'GPU readings unavailable': 'Odczyty GPU są niedostępne',
    'Check the LACT service and graphics driver, then retry.': 'Sprawdź usługę LACT i sterownik graficzny, a następnie ponów próbę.',
    'Open LACT': 'Otwórz LACT', 'Refresh': 'Odśwież', 'Could not open LACT.': 'Nie udało się otworzyć LACT.',
    'Reading GPU settings…': 'Odczytywanie ustawień GPU…', 'No compatible GPU found': 'Nie znaleziono zgodnej karty graficznej',
    'LACT found no supported GPU. Check the graphics driver and refresh.':
        'LACT nie wykrył obsługiwanej karty. Sprawdź sterownik i odśwież widok.',
    'Temperature': 'Temperatura', 'Default profile': 'Profil domyślny', 'Graphics card': 'Karta graficzna',
    'Power draw': 'Pobór mocy', 'GPU clock': 'Zegar GPU', 'Fan speed': 'Wentylator', 'Unavailable': 'Brak danych',
    'Monitoring only': 'Tylko monitorowanie', 'Manual tuning': 'Ustawienia ręczne',
    'Discard': 'Odrzuć', 'Review changes': 'Przejrzyj zmiany', 'Use driver default': 'Przywróć ustawienie sterownika',
    'Voltage–frequency curve': 'Krzywa napięcia i częstotliwości',
    'Choose a voltage and set its clock. Flatten limits higher voltage points to that clock.':
        'Wybierz napięcie i ustaw zegar. Spłaszczenie ograniczy zegar dla wyższych napięć do tej wartości.',
    'Voltage point': 'Punkt napięcia', 'Flatten': 'Spłaszcz', 'Driver default': 'Domyślne sterownika',
    'Applied': 'Aktywne', 'Automatic': 'Automatycznie', 'Undo': 'Cofnij', 'Pending changes': 'Oczekujące zmiany',
    'No pending changes': 'Brak oczekujących zmian',
    'Save your work. Unstable settings can freeze the system. A short trial cannot prove stability.':
        'Zapisz pracę. Niestabilne ustawienia mogą zawiesić system. Krótka próba nie gwarantuje stabilności.',
    'LACT reverts unconfirmed changes. Close other tuning tools.':
        'LACT cofnie niezatwierdzone zmiany. Zamknij inne narzędzia do podkręcania.',
    'Back': 'Wstecz', 'Try settings': 'Wypróbuj', 'Checking GPU settings…': 'Sprawdzanie ustawień GPU…',
    'Revert now': 'Cofnij teraz', 'Keep settings': 'Zachowaj', 'Reverting in {n} s': 'Cofnięcie za {n} s',
    'Settings kept.': 'Zachowano ustawienia.', 'Previous settings restored.': 'Przywrócono poprzednie ustawienia.',
}


def tr(message):
    return messages(CATALOGS, POLISH).get(message, message)
