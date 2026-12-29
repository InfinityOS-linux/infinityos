"""Installation stories. Only the installer service can advance to the last one."""
from gi.repository import Gdk, Gsk, Gtk

# Each language has a heading, introduction and closing paragraph.
STORIES = (
    (("InfinityOS is our love letter\nto users and the community.",
      "By creating InfinityOS, we want to thank the entire\nLinux and open-source community who made this possible.",
      "We promise we won't stop pursuing the dream of building\nthe perfect OS - and we hope you'll help us make it happen."),
     ("InfinityOS to nasz list miłosny\ndo Was i całej społeczności.",
      "Tworząc InfinityOS, chcemy podziękować całej społeczności Linuksa\ni otwartego oprogramowania. To dzięki Wam ten projekt jest możliwy.",
      "Obiecujemy, że nie przestaniemy dążyć do stworzenia idealnego systemu.\nMamy nadzieję, że nam w tym pomożecie.")),
    (("If you love something, set it free.",
      "InfinityOS will always be open, free, and private.",
      "We will never collect any user data, and we will always protect\nour users from third parties. It’s your device - let’s keep it that way."),
     ("Jeśli coś kochasz, daj temu wolność.",
      "InfinityOS zawsze będzie otwarty, darmowy i przyjazny Twojej prywatności.",
      "Nigdy nie będziemy zbierać danych użytkowników i zawsze\nbędziemy chronić je przed osobami trzecimi. To Twoje urządzenie i niech tak zostanie.")),
    (("Less bloat. More flow.",
      "An operating system should stay out of your way and let you do your thing.",
      "No annoying pop-ups, no forced restarts, and no apps you never asked for.\nJust a clean, fast desktop ready to work (or play) the moment you log in."),
     ("Mniej balastu. Więcej swobody.",
      "System operacyjny powinien pozwolić Ci robić swoje i nie wchodzić w drogę.",
      "Bez irytujących okienek, wymuszonych restartów i niechcianych aplikacji.\nTylko czysty, szybki pulpit gotowy do pracy lub zabawy zaraz po zalogowaniu.")),
    (("All your worlds, one system.",
      "Switching to Linux shouldn't mean leaving your favorite tools or games behind.",
      "Whether you're here for work, gaming, or just browsing the web,\nwe've got you covered - with seamless app and game support built right in."),
     ("Wszystkie Twoje światy, jeden system.",
      "Przejście na Linuksa nie powinno oznaczać pożegnania z\nulubionymi narzędziami czy grami.",
      "Praca, gry, a może po prostu przeglądanie internetu?\nDzięki wbudowanej obsłudze aplikacji i gier możesz od razu zająć się tym, co lubisz.")),
    (("Built to fly.",
      "Your hardware deserves better than sluggish updates and background clutter.",
      "InfinityOS is tuned to be snappy and responsive, giving\nyour new machine room to breathe - and breathing new life into older gear."),
     ("Stworzony, by latać.",
      "Twój sprzęt zasługuje na więcej niż powolne aktualizacje i zbędne procesy w tle.",
      "InfinityOS błyskawicznie reaguje na Twoje polecenia.\nPozwala nowym komputerom rozwinąć skrzydła, a w starsze tchnie nowe życie.")),
    (("No corporate masters.",
      "We don't answer to shareholders, advertisers, or big tech giants.",
      "InfinityOS is built by people who simply love great software.\nEvery update is driven by common sense, passion, and feedback from folks like you."),
     ("Bez korporacyjnych szefów.",
      "Nie odpowiadamy przed akcjonariuszami, reklamodawcami ani gigantami technologicznymi.",
      "InfinityOS tworzą ludzie, którzy po prostu kochają dobre oprogramowanie.\nPrzy każdej aktualizacji kierujemy się zdrowym rozsądkiem, pasją i opiniami osób takich jak Ty.")),
    (("Almost there...",
      "We're putting the finishing touches on your new system.",
      "Grab a coffee, stretch your legs, and get ready\nto make this place your own. Welcome home."),
     ("Już prawie gotowe…",
      "Dopracowujemy ostatnie szczegóły Twojego nowego systemu.",
      "Zrób sobie kawę, rozprostuj nogi i przygotuj się,\nby urządzić się tutaj po swojemu. Witaj w domu.")),
)
FINAL = len(STORIES) - 1
FINISHING = ('Configuring language and startup', 'Creating account', 'Checking the installed system')
READ_MS = 16000

# Small line illustrations on a shared 96 × 80 grid.
ART = (
    'M21 21 H75 Q81 21 81 27 V61 Q81 67 75 67 H21 Q15 67 15 61 V27 Q15 21 21 21 Z '
    'M16 25 L37 42 M80 25 L59 42 M17 64 L35 47 M79 64 L61 47 '
    'M48 53 C27 39 42 32 48 39 C54 32 69 39 48 53 Z',
    'M33 35 V23 C33 1 63 1 63 23 M29 35 H67 Q73 35 73 41 V63 Q73 69 67 69 H29 Q23 69 23 63 V41 Q23 35 29 35 Z '
    'M48 50 V57 M48 47 A2 2 0 1 0 48.01 47 Z',
    'M19 30 H48 C66 30 58 5 45 14 Q42 16 42 19 M10 42 H72 C90 42 85 17 70 24 '
    'M23 54 H51 C69 54 62 77 48 69 Q45 67 45 64',
    'M75 41 A27 27 0 1 1 21 41 A27 27 0 1 1 75 41 Z '
    'M21 40 C-20 79 113 31 73 30 M51 25 Q61 27 62 34',
    'M12 35 L83 10 L62 69 L43 48 L29 60 L30 43 Z M30 43 L83 10 L43 48 M9 64 L17 56 M19 71 L24 66',
    'M57 28 A9 9 0 1 1 39 28 A9 9 0 1 1 57 28 Z M31 65 V59 C31 39 65 39 65 59 V65 Z '
    'M29 27 C15 24 13 44 28 43 M21 63 H10 V59 Q10 48 25 48 '
    'M67 27 C81 24 83 44 68 43 M75 63 H86 V59 Q86 48 71 48',
    'M19 32 H69 V44 Q69 62 51 62 H37 Q19 62 19 44 Z M69 35 C89 30 87 54 69 52 M15 70 H77 '
    'M32 22 C37 16 27 15 32 9 M44 22 C50 14 38 14 44 5 M56 22 C61 16 51 15 56 9',
)


class Emblem(Gtk.Widget):
    def __init__(self, number):
        super().__init__(width_request=72, height_request=60, halign=Gtk.Align.CENTER)
        self.path = Gsk.Path.parse(ART[number])

    def do_snapshot(self, snapshot):
        snapshot.scale(.75, .75)
        stroke = Gsk.Stroke.new(4.0)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        stroke.set_line_join(Gsk.LineJoin.ROUND)
        white = Gdk.RGBA()
        white.parse('white')
        snapshot.append_stroke(self.path, stroke, white)
