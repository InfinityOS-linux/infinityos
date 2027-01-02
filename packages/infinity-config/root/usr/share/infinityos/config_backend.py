"""GSettings mapping for Infinity Config's percentage controls."""

DOCK_SCHEMA = "org.gnome.shell.extensions.dash2dock-lite"
CURSOR_SCHEMA = "org.gnome.desktop.interface"
DOCK_DEFAULT = 0.21428571428571427
CURSOR_DEFAULT = 24


def dock_size(percent):
    return DOCK_DEFAULT * percent / 100


def cursor_size(percent):
    return max(1, round(CURSOR_DEFAULT * percent / 100))


def dock_percent(value):
    return max(20, min(200, round(value / DOCK_DEFAULT * 100)))


def cursor_percent(value):
    return max(20, min(200, 5 * round(value / CURSOR_DEFAULT * 20)))
