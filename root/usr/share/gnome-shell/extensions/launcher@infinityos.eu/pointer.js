// SPDX-License-Identifier: GPL-3.0-or-later
import {ControllerHints} from './hints.js';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Keyboard, KEYBOARD_ANIMATION_TIME} from 'resource:///org/gnome/shell/ui/keyboard.js';

const tr = text => GLib.dgettext('infinityos-shell', text);

const store = /^(steam(webhelper)?|epicgameslauncher|galaxyclient|gog galaxy|ubisoft connect|upc|uplay|ea(desktop|launcher)|battle\.net|rockstar games launcher|redlauncher)(\.exe)?$/i;
const game = /^(steam_app_\d+|gamescope|gamescope-session|unityplayer)$/i;
const prompt = /\b(sign[ -]?in|log[ -]?in|authentication|verify|verification|account linking|link account|cloud (sync|conflict)|installer|setup|eula|license agreement|zaloguj|logowanie|uwierzytelnianie|instalator)\b/i;

function modeFor(win, running) {
    if (Main.sessionMode.currentMode !== 'user' || Main.sessionMode.isLocked ||
        Main.sessionMode.isGreeter || GLib.getenv('INFINITYOS_TV_EXIT_REQUEST'))
        return 'off';
    if (Main.overview.visible)
        return Main.actionMode === Shell.ActionMode.OVERVIEW ? 'desktop' : 'off';
    if (Main.actionMode !== Shell.ActionMode.NORMAL) return 'off';
    if (!win || win.get_window_type() === Meta.WindowType.DESKTOP) return 'desktop';
    if (win.is_fullscreen()) return 'off';
    const title = win.get_title() ?? '';
    const id = win.get_wm_class() ?? '';
    const type = win.get_window_type();
    const dialog = type === Meta.WindowType.DIALOG || type === Meta.WindowType.MODAL_DIALOG;
    if ((!dialog && type !== Meta.WindowType.NORMAL) ||
        /^Infinity Launcher( \(DEBUG\))?$/.test(title) ||
        /^(polkit|gnome-shell|org\.gnome\.Shell|xdg-desktop-portal)/i.test(id))
        return 'off';

    const parent = win.get_transient_for()?.get_wm_class() ?? '';
    const related = store.test(id) || store.test(parent) || game.test(parent);
    // Unity's resolution picker can be a normal Proton window with the
    // same Steam class as the game. Stop forwarding as soon as Play
    // changes the title, even when the game reuses the same window.
    const steamApp = /^steam_app_\d+$/i.test(id);
    const picker = /\sConfiguration\s*$/i.test(title) &&
        (steamApp || /^(unityplayer|unitywndclass|wine|.+\.exe)$/i.test(id));
    if ((picker || (steamApp && dialog)) && !win.is_monitor_sized())
        return running ? 'auto' : 'manual';
    if (running && dialog && (related || (game.test(id) && prompt.test(title))))
        return 'auto';
    if (game.test(id))
        return 'off';
    // Unidentified desktop prompts require an explicit shortcut. Don't
    // intercept a normal game's controls, even in a borderless window.
    const app = Shell.WindowTracker.get_default().get_window_app(win);
    if (!store.test(id) && (win.is_monitor_sized() ||
        app?.get_app_info()?.get_categories?.()?.split(';').includes('Game')))
        return 'off';
    if (running && prompt.test(title) && (related || /^(wine|.*\.exe$)/i.test(id)))
        return 'auto';
    return 'manual';
}

export class PadPointer {
    constructor() {
        this.window = null;
        this.mode = 'off';
        this.epoch = 0;
        this._running = false;
        this._dismissed = new WeakSet();
    }

    get wantsHints() {
        return this._running && ['auto', 'manual'].includes(this.mode) && !this._dismissed.has(this.window);
    }

    _monitor() {
        return this.mode === 'desktop' ? global.display.get_current_monitor() : this.window.get_monitor();
    }

    _hideHints() {
        this._hints?.destroy();
        this._hints = null;
    }

    sync(running = false) {
        const win = global.display.focus_window;
        const mode = modeFor(win, running);
        if (win === this.window && this.mode === mode && this._running === running)
            return false;
        this._running = running;
        this.reset();
        this.window = win;
        this.mode = mode;
        this.epoch++;
        return true;
    }

    reset() {
        this._hideHints();
        this._closeKeyboard();
        this._device?.run_dispose();
        this._device = null;
    }

    _closeKeyboard() {
        const actor = this._keyboard;
        this._keyboard = null;
        if (actor?.visible)
            actor.close(true);
    }

    _toggleKeyboard() {
        // Use the focused window's monitor, even when the pointer is on a
        // different screen. Leave the user's accessibility preference alone.
        if (this._keyboard?.visible || Main.keyboard.visible) {
            if (Main.keyboard.visible)
                Main.keyboard.close();
            this._closeKeyboard();
            return;
        }
        Main.layoutManager.keyboardIndex = this._monitor();
        let actor = Main.keyboard.keyboardActor ?? this._temporary;
        if (!actor) {
            actor = new Keyboard();
            // The temporary login keyboard should not switch the user's
            // IBus engine to Typing Booster or learn from account fields.
            // Keep Shell's own accessibility keyboard unchanged.
            if (actor._keyboardController?.setOskCompletion)
                actor._keyboardController.setOskCompletion = async () => {};
            this._temporary = actor;
            // The temporary actor also needs cleanup if Hide was tapped
            // directly. Allow Shell's hide animation to restore unredirect.
            actor.connect('visibility-changed', () => {
                if (actor.visible)
                    return;
                if (this._keyboard === actor)
                    this._keyboard = null;
                GLib.timeout_add_once(GLib.PRIORITY_DEFAULT, KEYBOARD_ANIMATION_TIME + 50,
                    () => {
                        if (this._temporary !== actor || actor.visible)
                            return;
                        this._temporary = null;
                        actor.destroy();
                    });
            });
        }
        this._keyboard = actor;
        actor.open(true);
    }

    handle(line) {
        const [epoch, action, x, y] = line.split(' ');
        // Reject queued clicks after switching windows or returning to a game.
        if (+epoch !== this.epoch || this.mode === 'off' ||
            global.display.focus_window !== this.window || modeFor(this.window, this._running) !== this.mode)
            return;
        if (action === 'pad') {
            this._model = x;
            if (this.wantsHints && this._hints?.model !== x) {
                this._hideHints();
                this._hints = new ControllerHints(this.window, x);
            }
            return;
        }
        if (action === 'dismiss') {
            if (this.window && this.mode !== 'desktop') this._dismissed.add(this.window);
            this._hideHints();
            return;
        }
        if (action === 'unplug') {
            this.reset();
            return;
        }
        if (action === 'holding' || action === 'released') {
            this._hints?.holding(action === 'holding');
            return;
        }
        if (action === 'on' || action === 'off') {
            if (action === 'off')
                this.reset();
            const key = {ps4: '□', ps5: '□', switch: 'Y'}[this._model] ?? 'X';
            Main.osdWindowManager.showOne(this._monitor(),
                new Gio.ThemedIcon({name: 'input-mouse-symbolic'}),
                action === 'on' ? `${tr('Mouse mode')}  ·  ${key}  ${tr('Keyboard')}` : tr('Mouse mode off'), null, null);
            return;
        }
        if (action === 'keyboard') {
            this._toggleKeyboard();
            return;
        }
        this._device ??= global.stage.context.get_backend().get_default_seat()
            .create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        const now = GLib.get_monotonic_time();
        if (action === 'move' && Math.abs(+x) <= 100 && Math.abs(+y) <= 100) {
            this._device.notify_relative_motion(now, +x, +y);
        } else if (action === 'left' || action === 'right') {
            const button = action === 'left' ? Clutter.BUTTON_PRIMARY : Clutter.BUTTON_SECONDARY;
            this._device.notify_button(now, button, Clutter.ButtonState.PRESSED);
            this._device.notify_button(now, button, Clutter.ButtonState.RELEASED);
        } else if (action === 'scroll') {
            this._device.notify_discrete_scroll(now,
                +y < 0 ? Clutter.ScrollDirection.UP : Clutter.ScrollDirection.DOWN,
                Clutter.ScrollSource.WHEEL);
        }
    }
}
