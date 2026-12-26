// SPDX-License-Identifier: GPL-3.0-or-later
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import {WindowSwitcherPopup} from 'resource:///org/gnome/shell/ui/altTab.js';
import {FocusHistory} from './history.mjs';

export default class RecentWindows extends Extension {
    enable() {
        const history = new FocusHistory();
        const record = () => history.record(global.display.focus_window);
        this._focusId = global.display.connect('notify::focus-window', record);
        record();

        // Shell starts at index 1. Order the candidates before it creates the
        // popup so repeated Tab presses use one snapshot until Alt is released.
        this._injections = new InjectionManager();
        this._injections.overrideMethod(WindowSwitcherPopup.prototype, '_getWindowList',
            original => function (...args) {
                return history.ordered(original.apply(this, args));
            });
    }

    disable() {
        this._injections.clear();
        this._injections = null;
        global.display.disconnect(this._focusId);
        this._focusId = 0;
    }
}
