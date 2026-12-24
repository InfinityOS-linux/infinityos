// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {SelectArea, captureScreenshot} from 'resource:///org/gnome/shell/ui/screenshot.js';

const AREA = 'infinity-capture-area';
const STOP = 'infinity-stop-recording';
const selectionModes = Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW;

// Match the native recording shortcut, including while a menu is open.
const recordingModes = Shell.ActionMode.ALL & ~(Shell.ActionMode.LOGIN_SCREEN |
    Shell.ActionMode.LOCK_SCREEN | Shell.ActionMode.UNLOCK_SCREEN);

export class CaptureShortcuts {
    constructor(settings) {
        this._settings = settings;
        this._ui = Main.screenshotUI;
        Main.wm.addKeybinding(AREA, settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
            selectionModes, () => this._select().catch(logError));
        this._ui.connectObject('notify::screencast-in-progress', () => this._syncStop(), this);
        Main.sessionMode.connectObject('updated', () => this._cancel(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._cancel(), this);
        this._syncStop();
    }

    setGameStop(stop) {
        this._gameStop = stop;
        this._syncStop();
    }

    _syncStop() {
        const recording = Boolean(this._ui.screencast_in_progress || this._gameStop);
        if (recording && !this._stopBound) {
            Main.wm.addKeybinding(STOP, this._settings, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT,
                recordingModes, () => {
                    this._gameStop?.();
                    if (this._ui.screencast_in_progress) this._ui.stopScreencast().catch(logError);
                });
        } else if (!recording && this._stopBound) {
            Main.wm.removeKeybinding(STOP);
        }
        this._stopBound = recording;
    }

    async _select() {
        if (this._request || this._ui.visible || this._ui.screencast_in_progress ||
            Main.sessionMode.isLocked || Main.sessionMode.isGreeter)
            return;

        const request = {};
        this._request = request;
        try {
            const selector = new SelectArea();
            request.selector = selector;
            // GrabHelper handles Escape in the capture phase. SelectArea
            // already has a rectangle while it fades, so remember cancellation
            // even if selectAsync() returns that rectangle after ungrabbing.
            const keys = new Clutter.KeyController();
            keys.connect('key-press', () => {
                const [, key] = keys.get_key();
                if (key === Clutter.KEY_Escape)
                    request.cancelled = true;
                if (key !== Clutter.KEY_space || selector._startX >= 0)
                    return Clutter.EVENT_PROPAGATE;
                request.window = true;
                selector._grabHelper.ungrab();
                return Clutter.EVENT_STOP;
            });
            selector.add_action_full('infinity-capture-keys', Clutter.EventPhase.CAPTURE, keys);
            const rect = await selector.selectAsync();
            request.selector = null;
            if (request !== this._request || request.cancelled) return;
            selector.hide();
            if (request.window) {
                await this._pickWindow(request);
                return;
            }
            // A press without a drag can leave SelectArea's endpoint at (0, 0).
            if (!rect || !selector._rubberband.visible || rect.width < 2 || rect.height < 2) return;

            const shooter = new Shell.Screenshot();
            const [content, scale] = await shooter.screenshot_stage_to_content();
            if (request !== this._request) return;
            const geometry = [rect.x, rect.y, rect.width, rect.height].map(n => Math.round(n * scale));
            await captureScreenshot(content.get_texture(), geometry, scale, null);
        } finally {
            if (this._request === request) this._request = null;
        }
    }

    async _pickWindow(request) {
        const ui = this._ui;
        await ui.open();
        if (!ui.visible) return;
        if (request !== this._request || !ui._windowButton.reactive) {
            ui.close(true);
            return;
        }

        ui._windowButton.checked = true;
        // Limit one-click capture to this invocation of the native window picker.
        // Switching tools or closing the picker restores normal Print Screen use.
        this._picker = {};
        ui.connectObject('closed', () => this._clearPicker(), this._picker);
        ui._windowButton.connectObject('notify::checked', () => this._clearPicker(), this._picker);
        for (const selector of ui._windowSelectors) {
            for (const window of selector.windows()) {
                window.connectObject('clicked', () => {
                    this._clearPicker();
                    if (ui._shotButton.checked && ui._windowButton.checked && window.checked)
                        ui._onCaptureButtonClicked().catch(logError);
                }, this._picker);
            }
        }
    }

    _clearPicker() {
        if (!this._picker) return;
        this._ui.disconnectObject(this._picker);
        this._ui._windowButton.disconnectObject(this._picker);
        for (const selector of this._ui._windowSelectors)
            for (const window of selector.windows())
                window.disconnectObject(this._picker);
        this._picker = null;
    }

    _cancel() {
        const selector = this._request?.selector;
        this._request = null;
        if (selector?._grabHelper.isActorGrabbed(selector))
            selector._grabHelper.ungrab();
        this._clearPicker();
    }

    destroy() {
        this._cancel();
        Main.sessionMode.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        this._ui.disconnectObject(this);
        Main.wm.removeKeybinding(AREA);
        if (this._stopBound) Main.wm.removeKeybinding(STOP);
    }
}
