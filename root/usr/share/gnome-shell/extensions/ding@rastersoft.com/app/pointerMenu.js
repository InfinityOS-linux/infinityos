// SPDX-License-Identifier: GPL-3.0-only
import Gdk from 'gi://Gdk?version=4.0';
import Gtk from 'gi://Gtk?version=4.0';

export function trackMenuOrigin(popover, grid) {
    let layoutId;
    popover.connect('realize', () => {
        layoutId = popover.get_surface().connect_after('layout', (surface, width, height) =>
            animateMenuAtPointer(popover, grid, surface, width, height));
    });
    popover.connect('unrealize', () => popover.get_surface().disconnect(layoutId));
}

export function pointAt(popover, x, y) {
    const rect = new Gdk.Rectangle();
    rect.x = Math.round(x);
    rect.y = Math.round(y);
    rect.width = 1;
    rect.height = 1;
    popover.set_pointing_to(rect);
}

export function placeIconMenu(popover, item, x, y) {
    const grid = item.grid?._container;
    if (!grid)
        return false;

    const box = item.container;
    // Shift+F10 and the Menu key have no pointer event.
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
        x = box.get_width() / 2;
        y = box.get_height() / 2;
    }
    const [valid, left, top] = box.translate_coordinates(grid, x, y);
    if (!valid)
        return false;

    // Prefer the quadrant with room. GTK can still flip or slide a tall or
    // translated menu to keep it inside this monitor's work area.
    popover.set_has_arrow(false);
    // GTK mirrors START and END in RTL, but pointer coordinates stay physical.
    const openLeft = left > grid.get_width() / 2;
    const rtl = popover.get_direction() === Gtk.TextDirection.RTL;
    popover.set_halign(openLeft !== rtl ? Gtk.Align.END : Gtk.Align.START);
    popover.set_position(top > grid.get_height() / 2 ? Gtk.PositionType.TOP : Gtk.PositionType.BOTTOM);
    trackMenuOrigin(popover, grid);
    grid.put(popover, left, top);
    pointAt(popover, left, top);
    return true;
}

function animateMenuAtPointer(popover, grid, surface, width, height) {
    if (!popover.get_visible() || popover.has_css_class('menu-enter') || !Gtk.Settings.get_default().gtk_enable_animations)
        return;

    const [hasPoint, rect] = popover.get_pointing_to();
    if (!hasPoint || !surface.get_mapped() || width <= 1 || height <= 1)
        return;

    const [ok, x, y] = grid.translate_coordinates(popover, rect.x, rect.y);
    if (!ok)
        return;

    // GTK may flip or slide the popup on either axis to keep it on screen.
    // Compare in popup-local coordinates after the compositor places it.
    const edges = {
        'from-left': x < width / 3,
        'from-right': x > 2 * width / 3,
        'from-top': y < height / 3,
        'from-bottom': y > 2 * height / 3,
    };
    for (const [edge, active] of Object.entries(edges)) {
        if (active)
            popover.add_css_class(edge);
        else
            popover.remove_css_class(edge);
    }
    popover.add_css_class('menu-enter');
}
