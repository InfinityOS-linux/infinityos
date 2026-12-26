// SPDX-License-Identifier: GPL-3.0-or-later
export class FocusHistory {
    // Weak keys let closed windows disappear without keeping a second window list.
    #lastFocus = new WeakMap();
    #sequence = 0;

    record(window) {
        // Match GNOME's representation of attached dialogs in the switcher.
        if (window?.is_attached_dialog())
            window = window.get_transient_for();
        if (window && !window.skip_taskbar)
            this.#lastFocus.set(window, ++this.#sequence);
    }

    ordered(windows) {
        // Keep Shell's eligibility filters and its order for unseen windows.
        const rank = window => this.#lastFocus.get(window) ?? 0;
        return [...windows].sort((a, b) => rank(b) - rank(a));
    }
}
