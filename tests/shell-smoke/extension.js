import Gio from 'gi://Gio';
import GObject from 'gi://GObject';
import GLib from 'gi://GLib';
import GdkPixbuf from 'gi://GdkPixbuf';
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import Meta from 'gi://Meta';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import {NotificationMessage} from 'resource:///org/gnome/shell/ui/messageList.js';
import * as MessageTray from 'resource:///org/gnome/shell/ui/messageTray.js';
import {ClockMenu} from '../wack-shell@rinzler69-wastaken.github.com/clockMenu.js';
import {GameOverlay} from '../wack-shell@rinzler69-wastaken.github.com/gameOverlay/overlay.js';
import {KeyboardOsd} from '../wack-shell@rinzler69-wastaken.github.com/keyboardOsd.js';
import {BannerEntrance} from '../wack-shell@rinzler69-wastaken.github.com/bannerEntrance.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as ModalDialog from 'resource:///org/gnome/shell/ui/modalDialog.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import UserTray from '../wack-shell@rinzler69-wastaken.github.com/userTray.js';
import AppDashboard from '../wack-shell@rinzler69-wastaken.github.com/appDashboard.js';
import TerminalController from '../ghostty@infinityos.org/extension.js';
import Shell from 'gi://Shell';
import {DashIcon} from 'resource:///org/gnome/shell/ui/dash.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import {TerminalPullHandle} from '../ghostty@infinityos.org/pull-handle.js';
import {PanelBackdrop} from '../ghostty@infinityos.org/panel-backdrop.js';
import {HardwareMonitor} from '../ghostty@infinityos.org/hardware-monitor.js';
import {widgetChoices} from '../ghostty@infinityos.org/monitor-widgets.js';
import Raccoon from '../raccoonlauncher@shimafallah.github.io/extension.js';
import Updater from '../infinity-updater@infinityos.org/extension.js';
import {excludeFromDock} from '../dash2dock-animated@infinityos.org/dock-apps.mjs';
import {opticalMetrics} from '../dash2dock-animated@infinityos.org/optical-icons.mjs';
import {createDockBlurProxy, Dock} from '../dash2dock-animated@infinityos.org/dock.js';
import {Integrations} from '../dash2dock-animated@infinityos.org/integrations.js';
import {DashBlur} from '../blur-my-shell@aunetx/components/dash_to_dock.js';
import {Connections} from '../blur-my-shell@aunetx/conveniences/connections.js';
import {DockIcon, DockBackground, DockItemDotsOverlay} from '../dash2dock-animated@infinityos.org/dockItems.js';
import {DockItemList} from '../dash2dock-animated@infinityos.org/dockItemMenu.js';
import {Animator} from '../dash2dock-animated@infinityos.org/animator.js';
import {Dot} from '../dash2dock-animated@infinityos.org/apps/dot.js';
import {PanelBlur} from '../blur-my-shell@aunetx/components/panel.js';
import {MenuManager} from '../globalmenu@ShiroOSL.github.io/menuManager.js';
import {PopupBlur} from '../blur-my-shell@aunetx/components/popup.js';
import {Settings} from '../blur-my-shell@aunetx/settings/settings.js';
import {KEYS} from '../blur-my-shell@aunetx/settings/keys.js';
import {EffectsManager} from '../blur-my-shell@aunetx/pipelines/effects_manager.js';
import BlurMyShell from '../blur-my-shell@aunetx/extension.js';
import PanelIndicators from '../wack-shell@rinzler69-wastaken.github.com/panelIndicators.js';
import {DesktopCorner} from '../wack-shell@rinzler69-wastaken.github.com/desktopCorner.js';
import {WackWorkspaceButton} from '../wack-shell@rinzler69-wastaken.github.com/panelComponents.js';
import RamdriveRestart from '../wack-shell@rinzler69-wastaken.github.com/ramdriveRestart.js';
import {SessionBadge} from '../wack-shell@rinzler69-wastaken.github.com/sessionBadge.js';
import {UnlockDialog} from 'resource:///org/gnome/shell/ui/unlockDialog.js';
import {LockScreenPlayer} from '../media-controller@infinityos.org/lockScreenPlayer.js';
import SecurityIndicator from '../infinity-security@infinityos.org/extension.js';

function check(ok, message) { if (!ok) throw new Error(message); }

export default class Smoke extends Extension {
    enable() {
        this._objects = [];
        GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 3, () => {
            this.run().catch(error => { console.error(`INFINITY_SMOKE_FAIL ${error.message} ${error.stack}`); });
            return GLib.SOURCE_REMOVE;
        });
    }

    async _testDesktopCorner(pointer, window, wait) {
        const corner = new DesktopCorner();
        const enabled = corner._settings.get_boolean('enable-hot-corners');
        const move = async (x, y) => {
            pointer.notify_absolute_motion(GLib.get_monotonic_time(), x, y);
            await wait(120);
        };
        const push = async (dx, dy) => {
            await move(400, 200);
            await move(global.stage.width - 2, 2);
            for (let i = 0; i < 10; i++) {
                pointer.notify_relative_motion(GLib.get_monotonic_time(), dx, dy);
                await wait(35);
            }
            await wait(400);
        };
        try {
            corner._settings.set_boolean('enable-hot-corners', true);
            await push(0, -32);
            check(window.minimized, 'upward pressure in the top-right corner did not show the desktop');
            await push(32, 0);
            check(!window.minimized && global.display.focus_window === window,
                'rightward pressure on the panel did not restore window focus');
            window.minimize();
            await wait(400);
            await push(32, -32);
            check(window.minimized, 'the corner restored an independently minimized window');
            window.unminimize();
            corner._settings.set_boolean('enable-hot-corners', false);
            await wait(400);
            await push(32, -32);
            check(!window.minimized, 'disabled hot corners still changed the desktop');
        } finally {
            await move(400, 200);
            corner._settings.set_boolean('enable-hot-corners', enabled);
            corner.destroy();
        }
    }

    async _testGridDownloads(wait, openGrid) {
        const seat = global.stage.get_context().get_backend().get_default_seat();
        const pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        const keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const target = new St.Widget({x: 600, y: 700, width: 48, height: 48});
        const icon = new St.Icon({icon_name: 'folder-download', width: 48, height: 48, reactive: true});
        target.add_child(icon);
        target._menu = {};
        target._icon = icon;
        target._renderer = icon;
        icon._icon = icon;
        target._label = new St.Label();
        const services = {_downloadFiles: [{name: 'notes', icon: 'text-x-generic', path: '/tmp/notes', index: 0}],
            async checkDownloads() {}};
        const dock = {
            contains: actor => target.contains(actor), createItem: () => target, _monitor: {geometry_scale: 1, y: 0, height: global.stage.height},
            _iconSizeScaledDown: 48, _position: 'bottom', isVertical: Dock.prototype.isVertical,
            extension: {services, file_explorer: () => 'nautilus', items_pullout_angle: 1, downloads_icon_rotate_labels: false},
            _destroyList: Dock.prototype._destroyList, _updateIconEffect() {}, _beginAnimation() {},
        };
        dock._downloadsIcon = DockItemList.createItem(dock, {icon: '_downloadsIcon', items: '_downloadFiles'});
        const settings = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        const corners = settings.get_boolean('enable-hot-corners');
        const move = async (x, y) => {
            for (let attempt = 0; attempt < 4; attempt++) {
                pointer.notify_absolute_motion(GLib.get_monotonic_time(), x, y);
                await wait(80);
                const [px, py] = global.get_pointer();
                if (Math.hypot(px - x, py - y) < 2) return;
            }
            throw new Error(`Downloads pointer missed ${x},${y}: ${global.get_pointer()}`);
        };
        Main.layoutManager.addChrome(target);
        seat.inhibit_unfocus();
        try {
            // The virtual pointer starts at the hot corner. Move it off the
            // pressure barrier before opening the grid, then check every hit.
            settings.set_boolean('enable-hot-corners', false);
            await wait(200);
            await move(620, 400);
            openGrid();
            await wait();
            check(Main.overview.visible && Main.overview.dash.showAppsButton.checked,
                'App grid did not open');
            for (const [position, count] of [['bottom', 2], ['left', 1]]) {
                dock._position = position;
                if (position === 'left') {
                    services._downloadFiles = [];
                    target.set_position(10, 620);
                }
                await wait(100);
                await move(target.x + 24, target.y + 24);
                check(Main.overview.visible, 'Grid closed before the Downloads press');
                for (const state of [Clutter.ButtonState.PRESSED, Clutter.ButtonState.RELEASED]) {
                    pointer.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, state);
                    await wait(80);
                }
                const list = dock._list;
                check(list?.mapped && !list._hidden && list._box.get_n_children() === count,
                    `Downloads did not open over the app grid: ${position}, overview=${Main.overview.visible}, modal=${Main.modalCount}`);
                list.animate(210);
                const settings = St.Settings.get();
                if (settings.enable_animations && settings.reduced_motion !== St.ReducedMotion.REDUCE)
                    check(list._motion.elapsed === 210 && list._motion.elapsed < list._motion.duration,
                        'Downloads skipped its opening animation in the app grid');
                list.animate(600);
                await wait(80);
                const row = list._box.get_last_child()._icon;
                const [x, y] = row.get_transformed_position();
                const picked = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x + 20, y + 20);
                check(row.reactive && picked === row && !list._dragSource && Main.overview.visible,
                    'Downloads row is not interactive over the grid');
                for (const state of [Clutter.KeyState.PRESSED, Clutter.KeyState.RELEASED])
                    keyboard.notify_keyval(GLib.get_monotonic_time(), Clutter.KEY_Escape, state);
                await wait(100);
                check(list._hidden && Main.overview.visible && Main.overview.dash.showAppsButton.checked,
                    'Escape must dismiss Downloads before the app grid');
                list.animate(600);
                check(!dock._list, 'Downloads intercepts input after closing');
            }
        } finally {
            dock._destroyList();
            target._label.destroy();
            settings.set_boolean('enable-hot-corners', corners);
            Main.layoutManager.removeChrome(target);
            target.destroy();
            seat.uninhibit_unfocus();
        }
    }

    async _testDownloadsFan() {
        // Model the Wayland surface underneath the Shell artwork. The file
        // rectangles must reach that surface but gaps must dismiss the fan.
        const seat = global.stage.get_context().get_backend().get_default_seat();
        const pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        const area = new St.Widget({reactive: true, width: global.stage.width, height: global.stage.height});
        Main.uiGroup.add_child(area);
        const renderer = new St.Widget({x: 600, y: 700, width: 48, height: 48});
        area.add_child(renderer);
        const target = {_icon: {}, _renderer: renderer, _label: new St.Label()};
        renderer._icon = target._icon;
        const dock = {
            _downloadsIcon: target, _monitor: {geometry_scale: 1}, _iconSizeScaledDown: 48,
            _position: 'bottom', extension: {items_pullout_angle: 1, downloads_icon_rotate_labels: false},
            _destroyList: Dock.prototype._destroyList, _updateIconEffect() {}, _beginAnimation() {},
        };
        const frame = () => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, 80, () => {
            resolve(); return GLib.SOURCE_REMOVE;
        }));
        const pick = (x, y) => global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
        let leaked = false;
        area.connect('button-press-event', () => { leaked = true; return Clutter.EVENT_STOP; });
        seat.inhibit_unfocus();
        try {
            const list = dock._list = new DockItemList();
            list.dock = dock;
            Main.uiGroup.add_child(list);
            list.slideIn(target, [{name: 'Open Downloads', icon: 'folder-download'},
                {name: 'A', icon: 'text-x-generic'}, {name: 'B', icon: 'text-x-generic'}], 72);
            await frame();
            list.animate(600);
            await frame();
            const [open, ...files] = list._box.get_children();
            list.handOffRows([[500, 530, 155, 52], [470, 455, 190, 52]], files);
            await frame();
            check(pick(620, 550) === area && pick(530, 480) === area, 'Downloads intercepted a native file row');
            check(pick(624, 659) === open._icon, 'folder action disappeared');
            for (const [x, y] of [[120, 310], [610, 520], [624, 724]])
                check(list.contains(pick(x, y)), 'Downloads has an outside click hole');
            pointer.notify_absolute_motion(GLib.get_monotonic_time(), 610, 520);
            await frame();
            for (const state of [Clutter.ButtonState.PRESSED, Clutter.ButtonState.RELEASED]) {
                pointer.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, state);
                await frame();
            }
            check(list._hidden && !leaked, 'press between file rows did not dismiss Downloads exclusively');
            list.animate(600);
            check(!dock._list && renderer.opacity === 255, 'closing Downloads did not restore its launcher');
        } finally {
            dock._destroyList();
            target._label.destroy();
            area.destroy();
            seat.uninhibit_unfocus();
        }
    }

    async run() {
        const root = this.dir.get_parent();
        const metadata = uuid => {
            const dir = root.get_child(uuid);
            const [, bytes] = dir.get_child('metadata.json').load_contents(null);
            return {...JSON.parse(new TextDecoder().decode(bytes)), dir, path: dir.get_path()};
        };
        const theme = St.ThemeContext.get_for_stage(global.stage).get_theme();
        for (const uuid of ['ghostty@infinityos.org', 'infinity-security@infinityos.org', 'raccoonlauncher@shimafallah.github.io', 'infinity-updater@infinityos.org', 'wack-shell@rinzler69-wastaken.github.com']) {
            const file = root.get_child(uuid).get_child('stylesheet.css');
            if (file.query_exists(null)) theme.load_stylesheet(file);
        }
        const iconTheme = St.IconTheme.new();
        let iconLoaded = false;
        opticalMetrics(iconTheme, null, 'folder', () => { iconLoaded = true; });
        const terminal = metadata('ghostty@infinityos.org');
        const terminalController = new TerminalController(terminal);
        const appInfo = Gio.DesktopAppInfo.new_from_filename(GLib.getenv('INFINITY_SMOKE_TERMINAL_DESKTOP'));
        check(appInfo, 'terminal desktop entry is unavailable');
        const terminalApp = new Shell.App({app_info: appInfo});
        // DesktopAppInfo has no Shell.App.create_icon_texture(). A tiny drag
        // used to enter native DND and throw only after taking a modal grab.
        check(typeof appInfo.create_icon_texture === 'undefined', 'drag fixture must be DesktopAppInfo');
        const utilityIcon = new DockIcon(appInfo);
        const nativeAppIcon = new DashIcon(terminalApp);
        try {
            check(!utilityIcon.get_actions().some(action => action instanceof St.DndStartGesture),
                'utility launcher registers a drag gesture that can retain Shell input');
            check(!utilityIcon._draggable, 'utility launcher still owns a native draggable');
            check(utilityIcon.get_actions().some(action => action instanceof Clutter.ClickGesture),
                'disabling utility drag removed its context-menu gesture');
            check(utilityIcon.handleDragOver() === DND.DragMotionResult.CONTINUE && !utilityIcon.acceptDrop(),
                'utility launcher became an application folder/drop target');
            check(nativeAppIcon.get_actions().some(action => action instanceof St.DndStartGesture),
                'regular application drag was disabled globally');
            const dragActor = nativeAppIcon.getDragActor();
            check(dragActor instanceof Clutter.Actor, 'regular app cannot create a drag actor');
            dragActor.destroy();
        } finally {
            utilityIcon.destroy();
            nativeAppIcon.destroy();
        }

        let appRequests = 0;
        terminalController._launchFromApp = () => { appRequests++; };
        const originalAppActivate = Shell.App.prototype.activate;
        terminalController._installAppActivation();
        terminalApp.activate();
        terminalApp.activate_full(-1, global.get_current_time());
        terminalApp.open_new_window(-1);
        check(appRequests === 3, 'native Shell app activation bypassed the terminal controller');
        terminalController._removeAppActivation();
        check(Shell.App.prototype.activate === originalAppActivate, 'terminal app activation hook was not restored');

        const source = Gio.SettingsSchemaSource.new_from_directory(`${terminal.path}/schemas`, Gio.SettingsSchemaSource.get_default(), false);
        const settings = new Gio.Settings({settings_schema: source.lookup('org.infinityos.GhosTTY', true)});
        settings.set_strv('monitor-metrics', ['memory:used', ...widgetChoices.map(choice => choice.id)]);
        const wait = (ms = 750) => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => { resolve(); return GLib.SOURCE_REMOVE; }));
        Main.overview.hide();
        Main.welcomeDialog?.close();
        await wait();
        const modalActors = () => Main.modalActorFocusStack.map(({actor}) => actor.toString()).join(', ');
        check(Main.modalCount === 0, `startup retained modal input: ${modalActors()}`);
        const gameShell = metadata('wack-shell@rinzler69-wastaken.github.com');
        const gameSchemas = Gio.SettingsSchemaSource.new_from_directory(gameShell.path + '/schemas',
            Gio.SettingsSchemaSource.get_default(), false);
        const gameSettings = new Gio.Settings({
            settings_schema: gameSchemas.lookup('org.gnome.shell.extensions.wack-shell', true),
        });
        gameSettings.set_string('game-overlay-options', JSON.stringify({panelX: 2, panelY: -1, source: 'invalid', fpsLimit: 61, size: 'bad', mic: 'yes', replay: 999, discordMic: 'b'}));
        const overlay = new GameOverlay(gameSettings, null, GLib.getenv('INFINITY_GAME_HELPERS'));
        gameSettings.reset('game-overlay-options');
        check(overlay._prefs.source === 'window' && overlay._prefs.fpsLimit === 60 &&
            overlay._prefs.size === 'native' && !overlay._prefs.mic && !overlay._prefs.replay && !overlay._bindings._ids.size, 'invalid recording options survived');
        check(overlay._prefs.panelX === -1 && overlay._prefs.panelY === .5, 'unsafe saved panel position');
        await wait(); // Mutter applies new keybindings on the next main loop iteration.
        const gameKeys = global.stage.get_context().get_backend().get_default_seat()
            .create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const toggleGame = async () => {
            const chord = [Clutter.KEY_Control_L, Clutter.KEY_Shift_L, Clutter.KEY_g];
            for (const key of chord)
                gameKeys.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.PRESSED);
            for (const key of chord.reverse())
                gameKeys.notify_keyval(GLib.get_monotonic_time(), key, Clutter.KeyState.RELEASED);
            await wait();
        };
        try {
            await toggleGame();
            check(overlay._panel?.mapped && overlay._grab && Main.modalCount === 1,
                'game overlay did not take modal input');
            const shows = (actor, label) => actor.text === label || actor.accessible_name === label ||
                actor.get_children().some(child => shows(child, label));
            check(shows(overlay._panel, 'Infinity GameHub'), 'missing GameHub title');
            check(!overlay._record.visible && !overlay._recordDot.visible, 'idle recording UI on Performance');
            // First visits should build the final controls in a single pass.
            // Wait for slow CI helpers without selecting those tabs first.
            for (let i = 0; i < 40 && (!overlay._caps || !overlay._profile || !overlay._MediaPage); i++)
                await wait(100);
            check(overlay._caps && overlay._profile && overlay._MediaPage &&
                !overlay._media && !overlay._voice && !overlay._recorder && !overlay._obs._worker,
                'GameHub did not prepare inactive tabs without starting their workers');
            for (const tab of ['Recording', 'LSFG', 'Media']) {
                overlay._select(tab);
                const first = overlay._page.get_first_child();
                check(first && !overlay._loadingMedia && overlay._pendingDirection == null &&
                    !shows(overlay._page, 'Checking recording encoders…') &&
                    !shows(overlay._page, 'Checking Steam and the Vulkan layer…'), 'cold placeholder on ' + tab);
                await wait(250);
                check(overlay._page.get_first_child() === first, 'controls replaced during ' + tab + ' transition');
            }
            overlay._select('Performance');
            for (const state of [Clutter.KeyState.PRESSED, Clutter.KeyState.RELEASED])
                gameKeys.notify_keyval(GLib.get_monotonic_time(), Clutter.KEY_5, state);
            await wait();
            const voice = overlay._voice;
            check(voice && shows(overlay._page, 'Playback mix') && !overlay._record.visible,
                'key 5 did not open Voice');
            check(shows(overlay._page, 'Set shortcut') && shows(overlay._page, 'Start auto mix') &&
                !overlay._sessions.talk && !overlay._sessions.duck, 'voice features must start disabled');
            voice._buttons.Discord.emit('clicked', 1);
            check(shows(overlay._page, 'Discord audio') && !voice._actions.visible,
                'Discord must not expose Vesktop shortcuts');
            overlay._select('Performance');
            check(!overlay._voice && !voice._worker && !voice._timer, 'Voice did not retire');
            for (const state of [Clutter.KeyState.PRESSED, Clutter.KeyState.RELEASED])
                gameKeys.notify_keyval(GLib.get_monotonic_time(), Clutter.KEY_6, state);
            for (let i = 0; i < 8 && !overlay._media; i++) await wait();
            check(overlay._media && shows(overlay._page, 'System output'), 'key 6 did not open Media');
            check(!overlay._media._play.reactive && !overlay._record.visible, 'unexpected idle Media action');
            overlay._select('Voice');
            const motionSettings = St.Settings.get();
            if (motionSettings.enable_animations && motionSettings.reduced_motion !== St.ReducedMotion.REDUCE)
                check(overlay._page.opacity < 255 && overlay._page.translation_x < 0, 'missing backward tab transition');
            overlay._select('Media');
            overlay._select('Performance');
            await wait();
            check(overlay._page.opacity === 255 && !overlay._page.translation_x, 'rapid tab transition did not settle');
            overlay._select('Performance');
            check(overlay._page.opacity === 255, 'same-tab refresh replayed the transition');
            check(!overlay._media && !overlay._voice && !overlay._loadingMedia &&
                !shows(overlay._page, 'System output'), 'retired page became active');
            overlay._select('Shortcuts');
            check(shows(overlay._page, 'Gamepad navigation') && !overlay._controller &&
                shows(overlay._page, 'Bookmark replay'), 'GameHub shortcuts incomplete');
            const replayKey = '<Control><Shift>r';
            check(shows(overlay._page, 'Vesktop mute') && overlay._bindings.bind('saveReplay', replayKey),
                'shortcut assignment failed');
            check(!overlay._bindings.bind('discordMic', replayKey) && !overlay._bindings.bind('saveReplay', '<Control><Shift>g'),
                'shortcut conflict accepted');
            check(overlay._bindings.bind('saveReplay', ''), 'shortcut removal failed');
            check(overlay._bindings.bind('talk', '<Control><Shift>p') &&
                overlay._sessions.shortcut === 'Ctrl + Shift + P', 'push-to-talk binding failed');
            overlay._options.emit('clicked', 1);
            check(shows(overlay._page, 'Customize') && shows(overlay._page, 'Sharecast'), 'Options unavailable');
            overlay._select('OBS');
            check(shows(overlay._page, 'Connect to OBS') && !overlay._obs._worker, 'OBS connection was not opt-in');
            overlay._select('Customize');
            const switches = actor => [actor, ...actor.get_children().flatMap(switches)]
                .filter(a => a instanceof St.Button && a.toggle_mode);
            const flip = control => {
                control.checked = !control.checked;
                control.emit('clicked', 1);
            };
            const list = switches(overlay._page);
            check(list.length === 10, 'missing component switch');
            list.forEach(flip);
            check(!overlay._nav.visible && !overlay._pin.visible && !overlay._keysButton.visible &&
                !overlay._clipsButton.visible && !overlay._bindings._ids.size, 'hidden components remained active');
            overlay._select('Voice');
            check(!overlay._voice && overlay._tab === 'Customize' && overlay._home() === 'Options',
                'hidden Voice opened or Options unreachable');
            await toggleGame();
            await toggleGame();
            check(overlay._options.mapped && !overlay._nav.visible && !overlay._footer.visible,
                'empty GameHub cannot be customized');
            overlay._select('Customize');
            switches(overlay._page).forEach(flip);
            check(overlay._sessions.shortcut === 'Ctrl + Shift + P', 'shortcut not restored');
            overlay._select('Mini');
            check(shows(overlay._page, 'Vertical layout') && shows(overlay._page, 'Compact size') &&
                shows(overlay._page, 'Local mic status'), 'mini settings unavailable');
            const compact = switches(overlay._page).find(c => c.accessible_name === 'Compact size');
            flip(compact);
            check(JSON.parse(gameSettings.get_string('game-overlay-options')).compact, 'customization lost');
            flip(compact);
            check(overlay._bindings.bind('talk', ''), 'push-to-talk binding removal failed');
            overlay._select('Clips');
            await wait();
            check(shows(overlay._page, 'Refresh') && !shows(overlay._page, 'Loading local clips…'), 'clips page failed');
            overlay._select('Voice');
            check(!overlay._clips && shows(overlay._page, 'Profile'), 'missing playback profiles');
            const encoder = overlay._prefs.encoder;
            overlay._prefs.encoder = 'x264enc';
            overlay._caps = {encoders: {x264enc: 'H.264'}, folder: '/tmp', free: 1e9};
            overlay._select('Recording');
            check(overlay._record.visible && !overlay._recordDot.visible, 'missing idle recording control');
            overlay._prefs.gameOnly = true;
            overlay._select('Recording');
            check(!overlay._record.reactive && !shows(overlay._page, 'Desktop audio'),
                'game-only mode silently substituted desktop audio');
            overlay._prefs.gameOnly = false;
            overlay._prefs.replay = 30;
            overlay._select('Recording');
            check(shows(overlay._panel, 'Start replay'), 'replay mode missing');
            overlay._state = 'recording';
            let sent = null;
            overlay._recorder = {send: command => { sent = command; }};
            overlay._select('HUD');
            check(shows(overlay._page, 'Gamepad') && overlay._pause.label === 'Save clip', 'replay footer missing');
            overlay._activate('markReplay');
            check(sent === 'mark' && !overlay._clipping, 'bookmark triggered an export');
            overlay._pause.emit('clicked', 1);
            check(sent === 'clip', 'save action did not request a clip');
            overlay._clipping = false;
            overlay._recorder = null;
            overlay._prefs.replay = 0;
            check(overlay._recordDot.visible && !overlay._camera.visible, 'missing recording indicator on HUD');
            for (const state of ['selecting', 'saving', 'saved', 'error', null]) {
                overlay._state = state;
                overlay._refresh();
                check(!overlay._recordDot.visible && overlay._camera.visible && !overlay._record.visible,
                    'stale recording indicator or start control on HUD');
            }
            overlay._prefs.encoder = encoder;
            overlay._caps = null;
            // Steam files, the Linux Vulkan layer and a focused game are independent.
            overlay._profile = {steam: true, layer: false, game: null, enabled: false,
                settings: {model: 'lsfg-4.0', multiplier: 2, flow_scale: 1,
                    color_space: 'srgb', transfer_function: 'srgb'}};
            overlay._select('LSFG');
            check(shows(overlay._page, 'Save defaults') && shows(overlay._page, 'Next Multiplier') &&
                !shows(overlay._page, 'Install via Steam'), 'Steam installation masked by missing layer');
            overlay._profile.game = 'Race.exe';
            overlay._select('LSFG');
            check(shows(overlay._page, 'Save profile') && !shows(overlay._page, 'Install via Steam'),
                'LSFG profile unavailable without layer');
            overlay._profile = {error: 'Configuration conflict'};
            overlay._select('LSFG');
            check(shows(overlay._page, 'Configuration conflict') && !shows(overlay._page, 'Install via Steam'),
                'LSFG error mistaken for missing installation');
            overlay._profile = null;
            for (const tab of ['Recording', 'LSFG', 'HUD', 'Performance']) {
                overlay._select(tab);
                check(overlay._page.get_n_children() > 0, 'missing overlay tab ' + tab);
                if (tab !== 'Recording') check(!overlay._record.visible, 'unexpected Start recording on ' + tab);
            }
            const position = overlay._prefs.position;
            overlay._prefs.panelX = 1;
            overlay._prefs.panelY = 1;
            overlay._layout();
            const motion = overlay._motion;
            check(motion.layer.x + motion.width <= overlay._monitor.width &&
                motion.layer.y + motion.height <= overlay._monitor.height, 'GameHub crossed the screen edge');
            check(shows(overlay._footer, 'Pin') && shows(overlay._footer, 'Pin Minibar'),
                'missing GameHub pin choices');
            overlay._pin.emit('clicked', 1);
            await wait();
            check(overlay._hud?.mapped && !overlay._hud.reactive && Main.modalCount === 0,
                'pinned HUD blocked game input');
            await toggleGame();
            check(overlay._panel?.visible && !overlay._hud.visible, 'game overlay did not reopen');
            check(overlay._prefs.position === position && !overlay._closing &&
                overlay._motion.layer.x === Math.round(motion.pad + motion.dx),
                'GameHub and mini HUD position diverged');
            overlay._pinFull.emit('clicked', 1);
            await wait();
            check(overlay._floating && !overlay._pinned && overlay._panel.mapped &&
                !overlay._motion.shade.visible && !overlay._motion.wave && !overlay._grab &&
                !overlay._root.reactive && !Main.modalCount && overlay._timer && !overlay._controller,
                'floating GameHub kept the shade or input grab, or lost live readings');
            await toggleGame();
            check(!overlay._panel && !overlay._hud && !overlay._closing && !overlay._floating,
                'floating GameHub failed to dismiss cleanly');
            const game = Gio.Subprocess.new(['python3', this.dir.get_child('game-client.py').get_path()],
                Gio.SubprocessFlags.NONE);
            const gameSeat = global.stage.get_context().get_backend().get_default_seat();
            const pointer = gameSeat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
            const checkLayer = actor => {
                const stack = Main.uiGroup.get_children();
                check(actor?.mapped && stack.indexOf(actor) > stack.indexOf(global.top_window_group) &&
                    stack.indexOf(actor) < stack.indexOf(Main.layoutManager.modalDialogGroup),
                    'pin must stay above game surfaces and below system dialogs');
            };
            // Headless Mutter can drop pointer focus without a hardware mouse.
            gameSeat.inhibit_unfocus();
            try {
                for (let i = 0; i < 50 && global.display.focus_window?.get_title() !== 'Game smoke'; i++)
                    await wait(100);
                const win = global.display.focus_window;
                check(win?.get_title() === 'Game smoke' && win.is_fullscreen(), 'fullscreen game did not map');
                await toggleGame();
                overlay._pin.emit('clicked', 1);
                await wait();
                checkLayer(overlay._hud);
                await toggleGame();
                overlay._pinFull.emit('clicked', 1);
                win.unmake_fullscreen();
                await wait();
                checkLayer(overlay._root);
                win.make_fullscreen();
                await wait();
                checkLayer(overlay._root);
                // GNOME startup banners can cover the panel header in CI.
                // Click through the centre of the actual scaled game panel.
                const [left, top] = overlay._motion.layer.get_transformed_position();
                const [width, height] = overlay._motion.layer.get_transformed_size();
                const x = Math.round(left + width / 2), y = Math.round(top + height / 2);
                // As in the GTK cursor test, the first motion can be clamped to y=0.
                for (let i = 0; i < 2; i++) {
                    pointer.notify_absolute_motion(GLib.get_monotonic_time(), x, y);
                    gameSeat.warp_pointer(x, y);
                    global.stage.queue_redraw();
                    await wait(250);
                }
                const [px, py] = global.get_pointer();
                check(px === x && py === y, `game pointer at ${px},${py}, expected ${x},${y}`);
                const target = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
                check(target && !overlay._root.contains(target), 'pinned GameHub captured pointer input');
                for (const state of [Clutter.ButtonState.PRESSED, Clutter.ButtonState.RELEASED]) {
                    pointer.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, state);
                    await wait(100);
                }
                for (let i = 0; i < 20 && win.get_title() !== 'Game clicked'; i++) await wait(100);
                check(global.display.focus_window === win, 'fullscreen game lost focus');
                check(win.get_title() === 'Game clicked', `fullscreen game missed click through panel on ${target}`);
                Main.overview.show();
                await wait();
                check(!overlay._root?.mapped, 'pinned panel was visible over the overview');
                Main.overview.hide();
                await wait();
                checkLayer(overlay._root);
                await toggleGame();
            } finally {
                gameSeat.uninhibit_unfocus();
                pointer.run_dispose();
                game.force_exit();
                await wait();
            }
        } finally {
            overlay.destroy();
        }
        check(!overlay._worker && !overlay._timer && !overlay._hud && !Main.modalCount,
            'game overlay leaked a timer, sensor or modal input');
        // The separate terminal strip is reactive and covers the top of
        // the pinned panel. Map it only after the fullscreen input test.
        const monitor = new HardwareMonitor({path: terminal.path, getSettings: () => settings, openPreferences() {}}, () => {});
        this._objects.push({disable: () => monitor.destroy()});
        monitor.sync({x: 0, y: 150, width: 1280}, true);
        const screenshot = new Shell.Screenshot();
        const stageImage = async () => {
            // Capture the full stage so the blur kernel can sample surrounding
            // pixels. A one-pixel pick_color capture clips those neighbours.
            const stream = Gio.MemoryOutputStream.new_resizable();
            await screenshot.screenshot(false, stream);
            stream.close(null);
            const loader = GdkPixbuf.PixbufLoader.new();
            loader.write(stream.steal_as_bytes().get_data()); loader.close();
            return loader.get_pixbuf();
        };
        const edgeContrast = async (edgeX, sampleY) => {
            const image = await stageImage();
            const pixels = image.get_pixels();
            const at = x => pixels[sampleY * image.rowstride + x * image.n_channels];
            const left = at(edgeX - 6), right = at(edgeX + 6);
            return {left, right, contrast: right - left};
        };
        const checkBackdrop = async (surface, edge, y, label, settle = 750) => {
            const field = new St.Widget({width: global.stage.width, height: global.stage.height,
                style: 'background-color: black;'});
            field.add_child(new St.Widget({x: edge, width: global.stage.width - edge,
                height: global.stage.height, style: 'background-color: white;'}));
            surface.parent.insert_child_below(field, surface.actor);
            try {
                await wait(settle);
                const blurred = await edgeContrast(edge, y);
                surface.pipeline.effect.enabled = false;
                await wait(settle);
                const sharp = await edgeContrast(edge, y);
                if (surface.is_notification_surface?.())
                    console.log('INFINITY_NOTIFICATION_BLUR_PIXELS ' + JSON.stringify({label, blurred, sharp}));
                check(sharp.contrast > 20 && blurred.contrast + 6 < sharp.contrast,
                    `${label} obscures the wallpaper or lacks blur: ${JSON.stringify({blurred, sharp})}`);
            } finally {
                surface.pipeline.effect.enabled = true;
                field.destroy();
            }
        };
        const popupSettings = new Settings(KEYS, Gio.Settings.new('org.gnome.shell.extensions.blur-my-shell'));
        const effectSignals = new Connections();
        const popupEffects = new EffectsManager(effectSignals);
        const popups = new PopupBlur(new Connections(), popupSettings, popupEffects);
        const globalMenuExtension = new Extension(metadata('globalmenu@ShiroOSL.github.io'));
        const globalMenus = new MenuManager(globalMenuExtension.uuid, globalMenuExtension.getSettings());
        const panel = new Extension(metadata('wack-shell@rinzler69-wastaken.github.com'));
        panel.initTranslations();
        panel._settings = panel.getSettings();
        panel._settings.set_int('workspace-widget-type', 2);
        panel._desktopCorner = new DesktopCorner();
        const logo = new WackWorkspaceButton(panel);
        Main.panel.addToStatusArea('wack-workspace-button', logo, 0, 'left');
        const rows = logo.menu._getMenuItems().filter(item => item.reactive);
        check(rows.length === 9 && rows.map(row => row.label?.text ?? row.get_children().find(c => c instanceof St.Label)?.text).join('|') ===
            'About InfinityOS|Recent Items|Show All Windows|Show Desktop|Force Quit…|InfinityConfig|InfinityApps|System Settings|InfinityLauncher',
            'Infinity menu order or actions changed');
        try {
            popups.enable();
            globalMenus.updateMenuForWindow(null);
            check(globalMenus._buttons.length === 7, 'expected all seven desktop panel menus');
            for (const [variant, preference, tint] of [['Dark', 'prefer-dark', 7], ['Light', 'default', 226]]) {
                const css = Gio.File.new_for_path(`${GLib.getenv('INFINITY_SMOKE_THEMES')}/Orchis-Purple-${variant}-Compact/gnome-shell/gnome-shell.css`);
                theme.load_stylesheet(css);
                try {
                    popups.interface_settings.set_string('gtk-theme', `Orchis-Purple-${variant}-Compact`);
                    popups.interface_settings.set_string('color-scheme', preference);
                    await wait(200); // Let the new panel height propagate to the work area.
                    const keyboard = new KeyboardOsd();
                    const manager = Main.osdWindowManager;
                    const osd = manager._osdWindows[0];
                    const row = osd._hbox;
                    const original = [osd.x_align, osd.y_align, osd.translation_x, osd.translation_y];
                    const restored = () => !row.has_style_class_name('infinity-osd') &&
                        [osd.x_align, osd.y_align, osd.translation_x, osd.translation_y].every((v, i) => v === original[i]);
                    try {
                        manager.showAll(Gio.ThemedIcon.new('audio-volume-medium-symbolic'), null, .65, 1);
                        await wait(300);
                        const [x, y] = row.get_transformed_position();
                        const surface = popups.surfaces.get(row);
                        const area = Main.layoutManager.getWorkAreaForMonitor(0);
                        check(surface?.blur_actor?.mapped && row.get_theme_node().get_background_color().alpha < 255,
                            `${variant} OSD missing popup blur`);
                        check(Math.round(x + row.width) === global.stage.width - 16 && Math.round(y) === area.y + 16 &&
                            row.get_last_child().text === '65%',
                            `misplaced ${variant} OSD at ${x},${y} width=${row.width}, work y=${area.y}, value=${row.get_last_child().text}`);
                        await checkBackdrop(surface, Math.round(x + row.width / 2), Math.round(y + 12),
                            `${variant} keyboard OSD`, 130);
                        manager.showOne(0, Gio.ThemedIcon.new('display-brightness-symbolic'), null, .8, 1);
                        check(row.get_last_child().text === '80%', 'stale brightness level');
                        manager.showAll(Gio.ThemedIcon.new('audio-volume-muted-symbolic'), null, null);
                        check(row.get_last_child().text === '0%', 'stale muted volume');
                        manager.showAll(Gio.ThemedIcon.new('audio-volume-overamplified-symbolic'), null, 1.25, 1.5);
                        check(row.get_last_child().text === '125%', 'overamplification clipped');
                        manager.showAll(Gio.ThemedIcon.new('input-gaming-symbolic'), 'GameHub', null);
                        check(restored() && osd._label.text === 'GameHub', 'unrelated OSD was changed');
                        manager.showAll(Gio.ThemedIcon.new('audio-volume-low-symbolic'), null, .2, 1);
                    } finally {
                        keyboard.destroy();
                        manager.hideAll();
                    }
                    check(restored(), 'keyboard OSD survived disable');
                    const clockBox = new St.BoxLayout({style_class: 'unlock-dialog-clock'});
                    const time = new St.Label({style_class: 'unlock-dialog-clock-time', text: '10:56 AM'});
                    const date = new St.Label({style_class: 'unlock-dialog-clock-date', text: 'Tuesday November 24'});
                    clockBox.add_child(time);
                    clockBox.add_child(date);
                    Main.uiGroup.add_child(clockBox);
                    try {
                        const face = time.get_theme_node().get_font();
                        check(face.get_family().includes('IBM Plex Sans') && face.get_weight() === 300,
                            `${variant} native clock font: ${face.to_string()}`);
                        check(date.get_theme_node().get_font().get_weight() === 400, 'clock rule changed date weight');
                    } finally { clockBox.destroy(); }
                    if (variant === 'Light') {
                        const shield = new St.Widget({style_class: 'infinity-light-unlock'});
                        const dialog = new St.BoxLayout({style_class: 'unlock-dialog'});
                        const name = new St.Label({style_class: 'user-widget-label', text: 'Test'});
                        const entry = new St.PasswordEntry({style_class: 'login-dialog-prompt-entry', hint_text: 'Password'});
                        dialog.add_child(name);
                        dialog.add_child(entry);
                        shield.add_child(dialog);
                        Main.uiGroup.add_child(shield);
                        try {
                            // Build the accessible relation while the hint is alive.
                            // GNOME 51 can otherwise first resolve it during a deferred
                            // style update after the disposable prompt was destroyed.
                            check(entry.get_accessible(), 'unlock field has no accessible object');
                            entry.add_style_pseudo_class('focus');
                            check(name.get_theme_node().get_foreground_color().red === 41, 'unreadable unlock username');
                            check(entry.get_theme_node().get_foreground_color().red === 41, 'unreadable password');
                            check(entry.get_theme_node().get_background_color().red === 250, 'missing light entry surface');
                        } finally { shield.destroy(); }
                    }
                    // The runner may have a startup notification or suppress banners.
                    // Give Shell's native widget its own bin, independent of the queue.
                    const bin = new St.Widget({x: 380, y: 80, layout_manager: new Clutter.BinLayout()});
                    Main.uiGroup.add_child(bin);
                    popups.track_container(bin);
                    const banners = new BannerEntrance(bin);
                    const phone = new MessageTray.Source({title: 'GSConnect', iconName: 'smartphone-symbolic'});
                    phone._appId = 'org.gnome.Shell.Extensions.GSConnect';
                    const note = new MessageTray.Notification({source: phone, title: 'Alex', body: 'Hello',
                        iconName: 'mail-unread-symbolic', resident: true});
                    let replies = 0;
                    note.addAction('Reply', () => replies++);
                    const banner = new NotificationMessage(note);
                    banner.add_style_class_name('notification-banner');
                    bin.add_child(banner);
                    try {
                        await wait();
                        check(banner?.notification === note, 'missing native notification');
                        const surface = popups.surfaces.get(banner);
                        const tint = banner.get_theme_node().get_background_color();
                        const tintAlpha = tint.alpha;
                        check(banner.has_style_class_name('infinity-phone-banner') && tint.green > tint.red,
                            variant + ' GSConnect banner missing glass tint');
                        check(surface?.blur_actor?.mapped && tintAlpha > 100 && tintAlpha < 200,
                            `${variant} notification has no translucent backdrop`);
                        const node = banner.get_theme_node();
                        const sides = [St.Side.TOP, St.Side.RIGHT, St.Side.BOTTOM, St.Side.LEFT];
                        check(sides.every(side => node.get_border_width(side) === 1 &&
                            node.get_border_color(side).to_string() === node.get_border_color(St.Side.TOP).to_string()),
                            `${variant} banner has inconsistent corner strokes`);
                        const height = banner.height;
                        banner.expand(false);
                        await wait();
                        const [left, top] = banner.get_transformed_position();
                        const blur = surface.blur_actor;
                        check(banner.height > height && blur.height === banner.height && blur.width === banner.width &&
                            blur.x === Math.round(left) && blur.y === Math.round(top) && !blur.reactive,
                            'notification blur does not follow expanded actions');
                        // Measure in the empty area to the right of the short message.
                        await checkBackdrop(surface, Math.round(left + banner.width - 75),
                            Math.round(top + height / 2), variant + ' notification');
                        note.urgency = MessageTray.Urgency.CRITICAL;
                        check(banner.has_style_class_name('infinity-urgent'), 'critical alert lost its border');
                        note.urgency = MessageTray.Urgency.NORMAL;
                        check(!banner.has_style_class_name('infinity-urgent'), 'urgent border stuck');
                        banner._buttonBox.get_first_child().emit('clicked', 1);
                        check(replies === 1, 'notification reply action failed');
                    } finally {
                        banner.destroy();
                        note.destroy();
                        phone.destroy();
                        banners.destroy();
                        bin.destroy();
                    }
                    check(!popups.surfaces.has(banner), 'dismissal left a notification backdrop');
                    // Test the actual tray hierarchy, including its entrance transform.
                    const tray = Main.messageTray;
                    const align = tray._bannerBin.x_align;
                    const files = new MessageTray.Source({title: 'Files', iconName: 'system-file-manager-symbolic'});
                    const savedFile = new MessageTray.Notification({source: files, title: 'Saved',
                        body: 'File ready', urgency: variant === 'Dark' ? MessageTray.Urgency.NORMAL : MessageTray.Urgency.CRITICAL});
                    try {
                        tray._bannerBin.x_align = Clutter.ActorAlign.END;
                        tray.add(files);
                        files.addNotification(savedFile);
                        await wait(650);
                        const native = tray._banner;
                        check(native?.notification === savedFile, 'Shell did not show the Files banner');
                        const surface = popups.surfaces.get(native);
                        const [left, top] = native.get_transformed_position();
                        check(surface?.blur_actor?.mapped && !surface.blur_actor.reactive &&
                            native.get_theme_node().get_background_color().alpha < 180 &&
                            left + native.width > global.stage.width - 50,
                            `${variant} app notification missing top-right glass at ${left},${top}`);
                        await checkBackdrop(surface, Math.round(left + native.width - 75),
                            Math.round(top + native.height / 2), variant + ' app notification', 250);
                        popupSettings.popup.BLUR_NOTIFICATIONS = false;
                        popups.destroy_blur(native);
                        popups.try_blur(native);
                        await wait(150);
                        check(!popups.surfaces.has(native) && native.get_theme_node().get_background_color().alpha === 255,
                            'banner did not return to opaque fallback when blur was removed');
                    } finally {
                        // Destroying the last notification also disposes its source.
                        savedFile.destroy();
                        popupSettings.popup.BLUR_NOTIFICATIONS = true;
                        tray._bannerBin.x_align = align;
                        await wait(400);
                    }
                    // Exercise the real session dialog in an isolated Shell. Never
                    // let its timeout contact the session manager or updater.
                    const session = Main.endSessionDialog;
                    const saved = [session._confirm, session._getUpdateState, session._loadSessions];
                    session._confirm = async () => { throw new Error('unexpected session confirmation'); };
                    session._getUpdateState = async () => variant === 'Light' ? 'prepared' : 'none';
                    session._loadSessions = async () => {};
                    const badge = new SessionBadge(session);
                    try {
                        const light = variant === 'Light';
                        await session.OpenAsync([light ? 2 : 1, 0, 60, []], {
                            return_value() {}, return_error_literal(_domain, _code, message) {throw new Error(message);},
                        });
                        await wait(400);
                        const card = session.dialogLayout._dialog;
                        const surface = popups.surfaces.get(card);
                        const color = card.get_theme_node().get_background_color();
                        const buttons = session.buttonLayout.get_children();
                        check(surface?.blur_actor?.mapped && surface.get_corner_radius() === 26 &&
                            color.red === (light ? 248 : 31) && color.alpha < 255 &&
                            session.contentLayout.get_theme_node().get_background_color().alpha === 0,
                            variant + ' session backdrop missing: ' + color.to_string());
                        check(buttons[1].get_theme_node().get_background_color().red === (light ? 105 : 197) &&
                            buttons[0].get_theme_node().get_background_color().alpha < 60 &&
                            buttons[0].height >= 42 && Math.abs(buttons[0].width - buttons[1].width) <= 1,
                            variant + ' session actions have incorrect style or geometry');
                        check(badge.backdrop.enabled && badge.icon.mapped && badge.ring.mapped && badge.ring.width >= 60 &&
                            badge.icon.icon_name === (light ? 'system-reboot-symbolic' : 'system-shutdown-symbolic'),
                            variant + ' session countdown missing');
                        check(session._checkBox.visible === light, 'pending updates choice changed');
                        await wait(1900);
                        check(badge.fraction > 0 && badge.fraction < 1, 'countdown did not follow Shell');
                    } finally {
                        session.cancel();
                        await wait();
                        badge.destroy();
                        [session._confirm, session._getUpdateState, session._loadSessions] = saved;
                    }
                    // Use Shell's modal input grab and the same widget hierarchy as polkit.
                    const prompt = new ModalDialog.ModalDialog({styleClass: 'prompt-dialog'});
                    const passwordBox = new St.BoxLayout({style_class: 'prompt-dialog-password-layout',
                        orientation: Clutter.Orientation.VERTICAL});
                    const password = new St.PasswordEntry({style_class: 'prompt-dialog-password-entry'});
                    const placeholder = new St.Label({style_class: 'prompt-dialog-null-label', text: ' '});
                    const errorLabel = new St.Label({style_class: 'prompt-dialog-error-label',
                        text: 'Authentication failed', visible: false});
                    passwordBox.add_child(password);
                    passwordBox.add_child(placeholder);
                    passwordBox.add_child(errorLabel);
                    prompt.contentLayout.add_child(passwordBox);
                    const confirm = prompt.addButton({label: 'Authenticate', action() {}});
                    try {
                        check(prompt.open(), 'could not open native password prompt');
                        await wait();
                        const card = prompt.contentLayout.get_parent();
                        const surface = popups.surfaces.get(card);
                        const color = card.get_theme_node().get_background_color();
                        check(surface?.blur_actor?.mapped && surface.pipeline.effect.get_actor() === surface.blur_actor,
                            'authentication card has no mapped blur');
                        check(color.red === (variant === 'Light' ? 248 : 31) && color.alpha < 255 &&
                            prompt.contentLayout.get_theme_node().get_background_color().alpha === 0,
                            'authentication card obscures its backdrop');
                        const bottom = actor => actor.get_transformed_position()[1] + actor.get_transformed_size()[1];
                        const gap = confirm.get_transformed_position()[1] - bottom(password);
                        check(gap >= 0 && gap <= 32, `unexpected password-to-button gap: ${gap}`);
                        placeholder.hide();
                        errorLabel.show();
                        await wait();
                        check(errorLabel.height > placeholder.get_preferred_height(-1)[1] &&
                            bottom(errorLabel) <= confirm.get_transformed_position()[1],
                            'authentication feedback overlaps the actions');
                    } finally {
                        prompt.close();
                        await wait();
                    }
                    const checkOpenMenu = async menu => {
                        await wait();
                        const color = menu.box.get_theme_node().get_background_color();
                        const surface = popups.surfaces.get(menu.box);
                        check(color.red === (variant === 'Light' ? 251 : tint) && color.alpha < 240, `${variant} menu material: ${color.to_string()}`);
                        check(surface?.blur_actor?.mapped && surface.pipeline.effect.get_actor() === surface.blur_actor,
                            'menu backdrop is missing a mapped native blur effect');
                        if (variant === 'Light') {
                            check(Math.abs(surface.pipeline.effect.brightness - 1) < .001,
                                'light menus still darken their backdrop');
                            if (menu === globalMenus._buttons[2].menu) {
                                // Sample the empty right margin of the open Edit menu.
                                const [left, top] = menu.box.get_transformed_position();
                                const [width, height] = menu.box.get_transformed_size();
                                const edge = Math.round(left + width - 24);
                                const y = Math.round(top + height / 2);
                                await checkBackdrop(surface, edge, y, 'light menu');
                            }
                        }
                        menu.close();
                        await wait();
                    };
                    const clockIndicator = Main.panel.statusArea.dateMenu;
                    const scroll = clockIndicator._messageList._scrollView;
                    const originalPolicy = scroll.vscrollbar_policy;
                    const clock = new ClockMenu(clockIndicator);
                    const source = new MessageTray.Source({title: 'Clock test', iconName: 'mail-unread-symbolic'});
                    const bannersEnabled = clock.notifications.get_boolean('show-banners');
                    try {
                        clock.dnd.toggle();
                        check(clock.notifications.get_boolean('show-banners') !== bannersEnabled,
                            'Do Not Disturb did not update system settings');
                        clock.notifications.set_boolean('show-banners', false);
                        Main.messageTray.add(source);
                        for (const title of ['First', 'Second', 'Third'])
                            source.addNotification(new MessageTray.Notification({source, title, body: 'Test', acknowledged: true}));
                        clockIndicator.menu.open();
                        await wait();
                        check(scroll.vscrollbar_policy === St.PolicyType.EXTERNAL && !scroll.vscrollbar_visible &&
                            scroll.enable_mouse_scrolling && scroll.enable_touch_scrolling,
                            'clock notifications must scroll without covering the cards');
                        const group = clock.view._notificationSourceToGroup.get(source);
                        const state = clock.groups.get(group);
                        const rows = () => group.get_children().filter(item => item.child?._header && item.mapped);
                        const fill = actor => actor.get_theme_node().get_background_color().to_string();
                        check(clock.dnd.state && state.count.text === '3' && rows().length === 1 &&
                            state.badge.mapped && Number(clock.total.text) >= 3, 'collapsed notification group is not one card');
                        const panelColor = clockIndicator.menu.box.get_theme_node().get_background_color();
                        const cardColor = clockIndicator._calendar.get_theme_node().get_background_color();
                        check(panelColor.alpha > 0 && panelColor.alpha < (variant === 'Dark' ? 150 : 200) &&
                            cardColor.alpha > 0 && cardColor.alpha < 200 && cardColor.red < (variant === 'Dark' ? 51 : 215),
                            `${variant} clock menu lost its translucent panel or darkened card tint`);
                        check(fill(rows()[0].child) === fill(clockIndicator._calendar) && fill(clockIndicator._calendar) === fill(clockIndicator._eventsItem),
                            `${variant} clock cards have different backgrounds`);
                        state.badge.emit('clicked', 1);
                        await wait();
                        check(group.expanded && rows().length === 3 && !state.badge.mapped &&
                            fill(group._headerBox) === fill(clockIndicator._calendar), 'expanded notification group lost its header or messages');
                        rows()[0].child.close();
                        await wait();
                        check(state.count.text === '2' && rows().length === 2, 'individual dismissal cleared a group');
                        clock.view.collapse();
                        await checkOpenMenu(clockIndicator.menu);
                        check(state.count.text === '2' && group.get_children().filter(i => i.child?._header && i.visible).length === 1,
                            'two-message stack did not collapse');
                    } finally {
                        clockIndicator.menu.close();
                        clock.notifications.set_boolean('show-banners', bannersEnabled);
                        clock.destroy();
                        source.destroy();
                    }
                    check(scroll.vscrollbar_policy === originalPolicy, 'clock teardown changed scrolling policy');
                    check(!clockIndicator.menu.box.has_style_class_name('infinity-clock') &&
                        clockIndicator._messageList._clearButton.get_parent() === clock.controls, 'clock teardown left custom controls');
                    for (const indicator of [logo, Main.panel.statusArea.quickSettings, ...globalMenus._buttons]) {
                        indicator.menu.open();
                        await checkOpenMenu(indicator.menu);
                    }
                    monitor._openMenu(-1);
                    const submenu = monitor._menu._getMenuItems().find(item => item.menu);
                    submenu.menu.open({animate: false});
                    await wait();
                    const action = submenu.menu._getMenuItems().find(item => item.reactive && item.label);
                    for (const row of [submenu, action]) {
                        check(row?.label, 'missing terminal menu action');
                        for (const state of ['focus', 'active', 'insensitive']) {
                            row.add_style_pseudo_class(state);
                            const ink = row.label.get_theme_node().get_foreground_color();
                            check(variant === 'Dark' ? ink.red > 165 : ink.red < 130,
                                `${variant} terminal menu label unreadable in ${state}`);
                            row.remove_style_pseudo_class(state);
                        }
                    }
                    await checkOpenMenu(monitor._menu);
                } finally {
                    theme.unload_stylesheet(css);
                }
            }
        } finally {
            logo.destroy();
            panel._desktopCorner.destroy();
            globalMenus.destroy();
            popups.disable();
            popups.interface_settings.reset('gtk-theme');
            popups.interface_settings.reset('color-scheme');
            popupEffects.destroy_all();
            effectSignals.disconnect_all();
            popupSettings.disconnect_all_settings();
        }
        // The app grid remains available independently of the Infinity menu.
        const overview = Main.overview;
        try {
            await this._testGridDownloads(wait, () => overview.showApps());
            overview.hide();
            await wait();
            check(!overview.visible, 'App grid did not close');
            overview.show();
            await wait();
            check(overview.visible && !overview.dash.showAppsButton.checked, 'workspace preview did not open');
            overview.dash.showAppsButton.checked = true;
            await wait();
            check(overview.visible && overview.dash.showAppsButton.checked, 'overview did not switch to the app grid');
        } finally {
            overview.hide();
            await wait();
        }
        const endDialog = Main.endSessionDialog;
        const savedEndMethods = {confirm: endDialog._confirm, state: endDialog._getUpdateState, sessions: endDialog._loadSessions};
        const ramdriveConfirmations = [];
        let occupiedRamdrive = true, failSave = true, expectedRamdriveAction = 'save';
        endDialog._confirm = async signal => { ramdriveConfirmations.push(signal); };
        endDialog._getUpdateState = async () => 'none';
        endDialog._loadSessions = async () => {};
        const restartPrompt = new RamdriveRestart(endDialog, () => occupiedRamdrive, async action => {
            check(action === expectedRamdriveAction, 'wrong RAMDrive action');
            if (failSave) throw new Error('fixture save failure');
            occupiedRamdrive = false;
        });
        const ramdriveBadge = new SessionBadge(endDialog);
        const ramdriveStylesheet = variant => Gio.File.new_for_path(
            `${GLib.getenv('INFINITY_SMOKE_THEMES')}/Orchis-Purple-${variant}-Compact/gnome-shell/gnome-shell.css`);
        const checkRamdrivePresentation = light => {
            const card = endDialog.dialogLayout._dialog;
            const [x, y] = card.get_transformed_position();
            const [width, height] = card.get_transformed_size();
            const monitor = Main.layoutManager.monitors[global.display.get_current_monitor()];
            check(Math.abs(x + width / 2 - monitor.x - monitor.width / 2) <= 1 &&
                Math.abs(y + height / 2 - monitor.y - monitor.height / 2) <= 1,
                `RAMDrive prompt is off center at ${x},${y} (${width}×${height})`);
            const message = endDialog._messageDialogContent;
            check(ramdriveBadge.icon.mapped && !ramdriveBadge.ring.visible, 'unexpected RAMDrive countdown');
            check([endDialog.contentLayout, message, message._title, message._description].every(actor =>
                actor.get_theme_node().get_background_color().alpha === 0), 'RAMDrive text has a separate background');
            check(card.get_theme_node().get_background_color().red === (light ? 255 : 25),
                'RAMDrive card does not match the Shell theme');
            const body = message._description.get_theme_node().get_foreground_color();
            check(light ? body.red < 90 : body.red > 200, 'RAMDrive description lacks contrast');
            const save = restartPrompt.buttons[1].get_theme_node().get_background_color();
            check(save.red === 105 && save.green === 70 && save.blue === 166, 'Save files does not use its accent color');
        };
        let ramdriveTheme = ramdriveStylesheet('Dark');
        theme.load_stylesheet(ramdriveTheme);
        try {
            await endDialog.OpenAsync([2, 0, 60, []], {
                return_value() {}, return_error_literal(_domain, _code, message) {throw new Error(message);},
            });
            await wait();
            check(restartPrompt.buttons.length === 2, 'RAMDrive restart choices missing');
            check(restartPrompt.buttons[0].label === 'Remove & Restart' && restartPrompt.buttons[1].label === 'Save files', 'RAMDrive button labels differ');
            check(!endDialog._timerId, 'RAMDrive restart countdown is active');
            checkRamdrivePresentation(false);
            await endDialog._confirm('ConfirmedReboot');
            check(ramdriveConfirmations.length === 0, 'automatic confirmation bypassed RAMDrive choices');
            await restartPrompt.prepare('save');
            check(ramdriveConfirmations.length === 0 && !restartPrompt.busy, 'failed save restarted or locked the dialog');
            failSave = false;
            await restartPrompt.prepare('save');
            check(ramdriveConfirmations.join() === 'ConfirmedReboot', 'successful save did not resume restart');

            endDialog.close();
            await wait();
            theme.unload_stylesheet(ramdriveTheme);
            ramdriveTheme = ramdriveStylesheet('Light');
            theme.load_stylesheet(ramdriveTheme);
            occupiedRamdrive = true;
            expectedRamdriveAction = 'clear';
            await endDialog.OpenAsync([1, 0, 60, []], {
                return_value() {}, return_error_literal(_domain, _code, message) {throw new Error(message);},
            });
            await wait();
            check(restartPrompt.buttons[0]?.label === 'Remove & Power Off' && restartPrompt.buttons[1]?.label === 'Save files',
                'RAMDrive power-off choices missing');
            checkRamdrivePresentation(true);
            check(!endDialog._timerId, 'RAMDrive power-off countdown is active');
            await endDialog._confirm('ConfirmedShutdown');
            check(ramdriveConfirmations.length === 1, 'automatic shutdown bypassed RAMDrive choices');
            await restartPrompt.prepare('clear');
            check(ramdriveConfirmations.join() === 'ConfirmedReboot,ConfirmedShutdown',
                'clearing RAMDrive did not resume the requested power off');
        } finally {
            ramdriveBadge.destroy();
            restartPrompt.destroy();
            theme.unload_stylesheet(ramdriveTheme);
            // The confirmation stub does not perform GNOME's normal dialog
            // fade-out. Always release its input grab before later client tests.
            endDialog.close();
            endDialog._confirm = savedEndMethods.confirm;
            endDialog._getUpdateState = savedEndMethods.state;
            endDialog._loadSessions = savedEndMethods.sessions;
        }
        await wait();
        check(Main.modalCount === 0, `RAMDrive fixture retained modal input: ${modalActors()}`);
        const dockOutline = new DockBackground({width: 420, height: 72});
        dockOutline._dock = {extension: {adaptive_background: true, panel_mode: false,
            computed_border_radius: 40, border_thickness: 1, _getPreferredColorScheme: () => 'dark'}};
        Main.layoutManager.addTopChrome(dockOutline);
        this._objects.push({disable: () => {
            Main.layoutManager.removeChrome(dockOutline); dockOutline.destroy();
        }});
        dockOutline.queue_repaint();
        // Inspect the native shadow outside the drawing area on a white wallpaper.
        const white = new St.Widget({x: 400, y: 300, width: 480, height: 150,
            style: 'background-color: white;'});
        Main.layoutManager.addTopChrome(white);
        try {
            const sample = new DockBackground({x: 30, y: 30, width: 420, height: 72});
            white.add_child(sample);
            const ext = {...dockOutline._dock.extension};
            sample._dock = {extension: ext};
            for (const scheme of ['light', 'dark']) {
                ext._getPreferredColorScheme = () => scheme;
                sample.syncAppearance(ext);
                await wait();
                const image = await stageImage();
                const pixels = image.get_pixels();
                const red = y => pixels[y * image.rowstride + 640 * image.n_channels];
                if (scheme === 'light') {
                    check(red(360) >= 245 && red(360) < 255, 'light dock needs a pearl fill without blur');
                    check(red(401) < 225 && red(405) < 247 && red(405) < red(432),
                        `light dock rim or shadow missing: ${red(401)} / ${red(405)} / ${red(432)}`);
                } else {
                    check(red(360) === 255 && red(405) === 255, 'light surface survived switching to dark');
                }
            }
        } finally {
            Main.layoutManager.removeChrome(white);
            white.destroy();
        }
        const dashboard = new AppDashboard();
        this._objects.push({disable: () => dashboard.destroy()});
        const preview = new St.Widget({width: 240, height: 150,
            style: 'background-color: #604080;'});
        Main.layoutManager.addTopChrome(preview);
        this._objects.push({disable: () => {
            Main.layoutManager.removeChrome(preview); preview.destroy();
        }});
        const dashboardBox = dashboard._box;
        dashboard._box = {_thumbnails: [preview]};
        try { dashboard._syncPreviews(); }
        finally { dashboard._box = dashboardBox; }
        check(dashboard._previews.has(preview), 'rounded preview shader failed to attach');
        await wait();
        check(iconLoaded, 'native dock icon measurement failed');
        // This opaque top-chrome fixture covers the first two widget targets.
        preview.hide();
        check(monitor._cells.length === 8, 'sensor/widget construction');
        for (const cell of monitor._cells.filter(cell => cell.actor.visible)) {
            check(cell.label.height > 0, `caption clipped: ${cell.id}`);
            check(cell.icon?.mapped && cell.shell?.visible, `widget icon missing: ${cell.id}`);
        }
        const weather = monitor._cells.find(cell => cell.id === 'widget:weather');
        check(weather.value.mapped && !weather.graph.visible, 'weather must display a reading without a meter');
        const weatherClient = monitor._widgets.weather;
        try {
            monitor._widgets.weather = {available: true, hasLocation: true, update() {},
                info: {get_location: () => ({get_name: () => 'Warszawa'}), is_valid: () => true,
                    get_temp: () => '−12 °C', get_symbolic_icon_name: () => 'weather-snow-symbolic'}};
            monitor._updateWidgets();
            await wait();
            check(weather.value.text === '−12 °C' && weather.value.has_style_class_name('temperature') &&
                weather.label.text === 'Warszawa' && !weather.graph.visible,
                'weather failed to show its temperature and location');
            check(weather.value.get_width() >= weather.value.get_preferred_width(-1)[1],
                'weather temperature is clipped');
        } finally {
            monitor._widgets.weather = weatherClient;
            monitor._updateWidgets();
        }
        check(monitor._divider?.mapped && monitor._divider.height >= 1, 'terminal widget section divider missing');
        const visibleCells = monitor._cells.filter(cell => cell.actor.visible);
        check(!visibleCells[0].separator.visible && visibleCells.slice(1).every(cell => cell.separator.mapped),
            'the continuous strip must separate only adjacent visible widgets');
        const [left] = visibleCells[0].actor.get_transformed_position();
        const last = visibleCells.at(-1).actor;
        const [lastX] = last.get_transformed_position();
        const [lastWidth] = last.get_transformed_size();
        check(Math.abs((left + lastX + lastWidth) / 2 - 640) < 2, 'monitor row is not centered');
        // Exercise Shell's PickMode.ALL path. Calling acceptDrop on a tile directly
        // missed a full-width decorative layer intercepting every real drop.
        const dragSeat = global.stage.get_context().get_backend().get_default_seat();
        dragSeat.inhibit_unfocus();
        const dragPointer = dragSeat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        try {
            const inputFrame = () => new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, 90, () => {
                resolve(); return GLib.SOURCE_REMOVE;
            }));
            const motion = async actor => {
                const [x, y] = actor.get_transformed_position();
                dragPointer.notify_absolute_motion(GLib.get_monotonic_time(), x + actor.width / 2, y + actor.height / 2);
                await inputFrame();
            };
            const press = state => dragPointer.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, state);
            const first = monitor._cells[0];
            const clock = monitor._cells.find(cell => cell.id === 'widget:clock');
            settings.set_boolean('monitor-clock-12h', true);
            await inputFrame();
            check(!clock.value.clutter_text.get_layout().is_ellipsized(), '12-hour clock is clipped');
            settings.set_boolean('monitor-clock-12h', false);
            const drag = async (from, to) => {
                await motion(from.actor);
                await motion(from.actor);
                const picked = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, ...global.get_pointer().slice(0, 2));
                check(from.actor.contains(picked), `pointer missed ${from.id} on ${picked} at ${global.get_pointer()}`);
                const targetIndex = monitor._cells.indexOf(to);
                press(Clutter.ButtonState.PRESSED);
                await inputFrame();
                const step = Math.sign(targetIndex - monitor._cells.indexOf(from));
                for (let i = monitor._cells.indexOf(from) + step; i !== targetIndex; i += step)
                    await motion(monitor._cells[i].actor);
                await motion(to.actor);
                const target = global.stage.get_actor_at_pos(Clutter.PickMode.ALL, ...global.get_pointer().slice(0, 2));
                check(monitor._dragging && monitor.actor.contains(target), `drag missed strip over ${target}`);
                press(Clutter.ButtonState.RELEASED);
                await wait();
                check(settings.get_strv('monitor-metrics')[targetIndex] === from.id && !monitor.menuOpen,
                    `pointer drag failed from ${from.id} to ${to.id} (${settings.get_strv('monitor-metrics')})`);
            };
            const originalIndex = monitor._cells.indexOf(clock);
            // Reproduce a system banner arriving above the widget strip. The
            // transparent, monitor-sized tray must not intercept either drop.
            const tray = Main.messageTray;
            const trayIndex = Main.uiGroup.get_children().indexOf(tray);
            // The runner may already have a startup notification. Its timeout
            // and the overview can change visibility and stacking mid-test.
            // Recreate the same tray geometry for each pick without touching
            // Shell's hidden-from-pick flag, which the drag must restore.
            const checkTray = async phase => {
                Main.uiGroup.set_child_above_sibling(tray, null);
                tray.show();
                await inputFrame();
                const [x, y] = clock.actor.get_transformed_position();
                const picked = global.stage.get_actor_at_pos(Clutter.PickMode.ALL,
                    x + clock.actor.width / 2, y + clock.actor.height / 2);
                check(picked === tray || tray.contains(picked),
                    `tray unavailable ${phase} widget drag: picked ${picked}, mapped=${tray.mapped}`);
            };
            try {
                // Place the row below the visible notification itself.
                monitor.sync({x: 0, y: 380, width: 1280}, true);
                await checkTray('before');
                await drag(clock, first);
                await checkTray('between');
                await drag(clock, monitor._cells[originalIndex]);
                await checkTray('after');
            } finally {
                Main.uiGroup.set_child_at_index(tray, trayIndex);
                tray._updateState();
                monitor.sync({x: 0, y: 150, width: 1280}, true);
                await inputFrame();
            }
            check(settings.get_strv('monitor-metrics')[0] === first.id, 'right drag failed');
            const pomo = monitor._cells.find(cell => cell.id === 'widget:pomodoro');
            await motion(pomo.buttons[0]);
            press(Clutter.ButtonState.PRESSED);
            await inputFrame();
            press(Clutter.ButtonState.RELEASED);
            await wait();
            check(monitor._widgets.timers[pomo.id].running && !monitor.menuOpen, 'Pomodoro button opened a menu');
            monitor._widgets.command(pomo.id, 'reset');
        } finally {
            dragPointer.run_dispose();
            dragSeat.uninhibit_unfocus();
        }
        // Native drag on an empty desktop can reveal the overview. The next
        // check models an open terminal outside the overview.
        Main.overview.hide();
        await wait();
        monitor._openMenu(-1); check(monitor.menuOpen, 'monitor menu failed');
        const shield = Main.layoutManager.screenShieldGroup;
        const chrome = Main.uiGroup.get_children();
        check(chrome.indexOf(monitor.actor) < chrome.indexOf(shield), 'widget strip is stacked above the screen shield');
        check(chrome.indexOf(monitor._menu.actor) < chrome.indexOf(shield), 'widget menu is stacked above the screen shield');
        const windowActor = new St.Widget({width: 1, height: 1});
        Main.uiGroup.add_child(windowActor);
        const rect = {x: 0, y: 150, width: 1280, height: 500};
        const tracked = {minimized: false, get_compositor_private: () => windowActor,
            showing_on_its_workspace: () => true, get_frame_rect: () => rect};
        terminalController._window = tracked;
        terminalController._resizeHandle = new St.Widget();
        terminalController._hardware = monitor;
        try {
            shield.show();
            terminalController._syncResizeHandle();
            check(!monitor.actor.visible && !monitor._menu.actor.visible, 'terminal widgets visible on the screen shield');
            shield.hide();
            terminalController._syncResizeHandle();
            check(monitor.actor.visible, 'widgets did not return to the open terminal');
            tracked.minimized = true;
            terminalController._syncResizeHandle();
            check(windowActor.mapped && !monitor.actor.visible, 'mapped but minimized terminal still shows widgets');
        } finally {
            shield.hide();
            terminalController._window = null;
            terminalController._hardware = null;
            terminalController._resizeHandle.destroy();
            terminalController._resizeHandle = null;
            windowActor.destroy();
            monitor.sync(rect, true);
        }
        monitor._widgets.stopwatch.toggle(); monitor._widgets.command('widget:timer', 'toggle');
        const iface = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        Main.overview.hide();
        await wait();
        const terminalWindow = {minimized: true};
        const pull = new TerminalPullHandle({_findWindow: () => terminalWindow});
        this._objects.push({disable: () => pull.destroy()});
        await wait();
        const primary = Main.layoutManager.primaryMonitor;
        check(Math.abs(pull.actor.x + pull.actor.width / 2 - primary.x - primary.width / 2) < 1, 'pull handle is not centered');
        check(pull.actor.visible, 'closed terminal has no pull handle');
        check(pull.actor.get_cursor_type() === Clutter.CursorType.GRAB, 'handle has no open glove cursor');
        pull.showGrabCursor();
        check(pull.cursorSurface.get_cursor_type() === Clutter.CursorType.GRABBING,
            'drag does not keep its closed glove over Wayland windows');
        pull.clearGrabCursor();
        check(!pull.cursorSurface && pull.actor.get_cursor_type() === Clutter.CursorType.GRAB,
            'drag cursor surface survives release');
        // Exercise the real BMS geometry and native GPU paint path. Mock-only
        // tests cannot detect a clipped-off handle or an invalid paint context.
        const {default: NativeBlur} = await import('gi://Blur');
        const blurGroup = new Meta.BackgroundGroup({width: 0, height: 0});
        const blurBackground = new St.Widget();
        blurBackground.add_effect(new NativeBlur.BlurEffect({
            mode: NativeBlur.BlurMode.BACKGROUND, radius: 56, brightness: .64,
        }));
        blurGroup.add_child(blurBackground);
        Main.panel.get_parent().insert_child_at_index(blurGroup, 0);
        const blurController = new PanelBlur(null, {DEBUG: false}, null);
        // Exercise the real matching-backdrop factory with native GPU effects.
        blurController.settings.panel = {STATIC_BLUR: false, PIPELINE: 'pipeline_default',
            SIGMA: 28, BRIGHTNESS: .64, CORNER_RADIUS: 0,
            settings: {connect: () => 0, disconnect() {}}};
        blurController.effects_manager = {
            new_native_dynamic_gaussian_blur_effect: params => new NativeBlur.BlurEffect({
                mode: NativeBlur.BlurMode.BACKGROUND,
                radius: params.unscaled_radius, brightness: params.brightness,
                corner_radius: params.unscaled_corner_radius ?? 0,
            }),
            remove: effect => effect.get_actor()?.remove_effect(effect),
        };
        const blurActors = {widgets: {panel: Main.panel, geometry_actor: Main.panel,
            panel_box: Main.panel.get_parent(), background: blurBackground,
            background_group: blurGroup}, static_blur: false, is_dtp_panel: false};
        blurController.actors_list.push(blurActors);
        blurController.enabled = true;
        const previousBlur = global.blur_my_shell;
        const redrawOwner = {_panel_blur: blurController, _settings: {HACKS_LEVEL: 1},
            _update_clipped_redraws: BlurMyShell.prototype._update_clipped_redraws,
            _disable_clipped_redraws() {
                this.fullRedraw = true;
                BlurMyShell.prototype._disable_clipped_redraws.call(this);
            },
            _reenable_clipped_redraws() {
                this.fullRedraw = false;
                BlurMyShell.prototype._reenable_clipped_redraws.call(this);
            }};
        global.blur_my_shell = redrawOwner;
        this._objects.push({disable: () => {
            global.blur_my_shell = previousBlur;
            blurController.enabled = false;
            blurGroup.destroy();
        }});
        blurController.update_size(blurActors);
        await wait();
        check(blurBackground.height === Main.panel.height, 'panel blur leaks below top bar');
        // Exercise the corners INSIDE the grip's allocation but outside the
        // actual curve. Sampling only beyond the allocation misses a dark box.
        const checkGrip = async () => {
            const panelBox = Main.panel.get_parent();
            const blue = new St.Widget({width: primary.width, height: 120,
                style: 'background-color: rgb(82, 102, 192);'});
            panelBox.get_parent().insert_child_below(blue, panelBox);
            try {
                Main.panel.statusArea.dateMenu.queue_redraw();
                pull.actor.queue_repaint();
                await wait();
                check(blurGroup.get_n_children() === 1 && blurGroup.get_first_child() === blurBackground,
                    'a second rectangular blur surface is painting below the panel');
                const image = await stageImage();
                const pixels = image.get_pixels();
                const [x, y] = pull.actor.get_transformed_position();
                const [w, h] = pull.actor.get_transformed_size();
                const blueAt = fraction => pixels[Math.floor(y + .7 * h) * image.rowstride +
                    Math.floor(x + fraction * w) * image.n_channels + 2];
                for (const fraction of [.03, .12, .88, .97])
                    check(Math.abs(blueAt(fraction) - 192) <= 2, 'rectangle visible outside the handle curve');
                check(blueAt(.45) < 170, 'missing handle fill');
            } finally {
                blue.destroy();
            }
        };
        await checkGrip();
        blurBackground.hide();
        check(pull.dim === 0, 'handle kept the hidden panel dimming');
        blurBackground.show();
        check(pull.dim > 0, 'handle did not restore the panel dimming');
        // Use the production discovery proxy and native BMS dock pipeline.
        const dockHolder = new St.Widget({width: 1280, height: 131, x: 0, y: 660,
            clip_to_allocation: true,
            offscreen_redirect: Clutter.OffscreenRedirect.ALWAYS});
        dockHolder._background = new DockBackground({x: 440, y: 57, width: 400, height: 60,
            style: 'background: rgba(18,18,23,.26); border-radius: 28px;'});
        dockHolder.add_child(dockHolder._background);
        dockHolder.extension = {computed_border_radius: 28, adaptive_background: false, panel_mode: false,
            border_thickness: 1, _getPreferredColorScheme: () => 'dark'};
        dockHolder._background._dock = dockHolder;
        dockHolder._slider = {get_child: () => dockHolder};
        const proxy = createDockBlurProxy(dockHolder);
        check(dockHolder.offscreen_redirect === 0,
            'dock parent still redirects its background blur into an isolated surface');
        Main.layoutManager.addTopChrome(dockHolder);
        redrawOwner._effects_manager = blurController.effects_manager;
        const dockConnections = new Connections();
        const dockSettings = {DEBUG: false, HACKS_LEVEL: 0,
            dash_to_dock: {STATIC_BLUR: false, SIGMA: 28, BRIGHTNESS: .9,
                CORNER_RADIUS: 28, OVERRIDE_BACKGROUND: false,
                settings: {connect: () => 0, disconnect() {}}}};
        const dockBlur = new DashBlur(dockConnections, dockSettings);
        this._objects.push({disable: () => {
            dockBlur.disable();
            Main.layoutManager.removeChrome(dockHolder); dockHolder.destroy();
        }});
        await wait();
        check(proxy.has_allocation() && proxy.width === dockHolder.width && proxy.height === dockHolder.height,
            'dock blur discovery proxy is unallocated');
        dockBlur.try_blur(dockHolder);
        await wait();
        check(dockBlur.dashes.length === 1, 'native dock blur did not attach');
        const dockInfo = dockBlur.dashes[0];
        check(dockInfo.background.width === 400 && dockInfo.background.height === 60,
            'native dock blur does not fill the visible pill');
        check(dockInfo.background.get_effects().length > 0, 'dock blur has no GPU effect');
        check(dockHolder.get_children().indexOf(dockInfo.background_group) <
            dockHolder.get_children().indexOf(dockHolder._background), 'dock blur covers its tint or icons');
        dockHolder._background.set_size(360, 56);
        await wait();
        check(dockInfo.background.width === 360 && dockInfo.background.height === 56,
            'dock blur did not follow pill resizing');
        dockHolder.hide();
        check(!dockInfo.background.is_mapped(), 'hidden dock left its blur visible');
        dockHolder.show();

        const group = new St.BoxLayout({width: 240, height: 56});
        const separator = new St.Widget();
        const mountSeparator = new St.Widget();
        const downloads = new St.Widget();
        const disk = new St.Widget();
        disk._mountType = true;
        for (const actor of [separator, mountSeparator, disk, downloads]) group.add_child(actor);
        dockHolder.add_child(group);
        const extraDock = {_extraIcons: group, _separator: separator,
            _mountSeparator: mountSeparator, _downloadsIcon: downloads};
        Dock.prototype._orderExtraIcons.call(extraDock);
        check(downloads.get_next_sibling() === mountSeparator && mountSeparator.get_next_sibling() === disk,
            'native extra dock order must be Downloads, divider, mounted drive');
        downloads._icon = {};
        downloads._renderer = {_dockCenter: [80.25, 28]};
        disk._icon = {};
        disk._renderer = {_dockCenter: [172.75, 28]};
        mountSeparator._prev = downloads;
        mountSeparator._next = disk;
        const dividerLayer = new St.Widget();
        dockHolder.add_child(dividerLayer);
        const dividerDock = {dash: {_box: group}, extension: {separator_thickness: 1},
            renderArea: dividerLayer, _separators: [mountSeparator]};
        const dividerAnimator = {_dividerRenderers: []};
        await wait();
        const origin = dividerLayer.get_transformed_position();
        Animator.prototype._drawDividers.call(dividerAnimator, dividerDock, false, 44, 1, origin);
        const line = dividerLayer.get_first_child();
        check(line.visible && line.width === 1 && line.height === 33 &&
            Math.abs(line.x + line.width / 2 - 126.5) <= 0.5,
            'native dock divider is absent, uneven or outside the Downloads and drive gap');
        group.remove_child(disk);
        disk.destroy();
        Dock.prototype._orderExtraIcons.call(extraDock);
        check(!mountSeparator.visible, 'drive divider remains after unmount');
        dividerDock._separators = [];
        Animator.prototype._drawDividers.call(dividerAnimator, dividerDock, false, 44, 1, origin);
        check(!line.visible, 'stale painted divider remains after unmount');
        const indicator = new DockItemDotsOverlay(new Dot(96));
        dividerLayer.add_child(indicator);
        indicator.update({appCount: 2, position: 'bottom', vertical: false,
            centerX: 84.25, centerY: 28, size: 44,
            extension: {running_indicator_style_options: ['dots'], running_indicator_style: 0}});
        check(indicator.x + indicator.width / 2 === 84.25, 'native running dots miss the icon center');
        group.destroy();
        dividerLayer.destroy();

        const dockTint = new St.Widget({name: 'wackPanelBackdropOverlay',
            style: 'background-color: rgba(80,60,110,.2);', reactive: false});
        Main.panel.add_child(dockTint);
        this._objects.push({disable: () => dockTint.destroy()});
        dockHolder.extension.adaptive_background = true;
        dockHolder._background.set_style('background: transparent;');
        await wait(); await wait();
        check(dockInfo.background_group._infinityPanelBackdrop, 'adaptive dock does not use the updater panel factory');
        const dockIntegration = new Integrations();
        const dockAnimator = {dock: dockHolder};
        dockHolder.animator = dockAnimator;
        dockHolder.extension.integrations = dockIntegration;
        dockInfo.background_group.hide();
        dockIntegration.bms_update_size(dockAnimator);
        Dock.prototype._updateTransparenies.call(dockHolder);
        await wait();
        check(dockInfo.background_group.visible && dockInfo.background.is_mapped(),
            'dock animator hides the working panel-matched blur');
        check(Math.abs(dockInfo.background.get_effects()[0].brightness - .64) < .001,
            'dock still uses its lighter independent blur brightness');
        check(dockInfo.background.get_effects()[0].corner_radius === 28, 'shared dock blur lost rounded corners');
        check(dockHolder._background._surfaceLayers?.some(color => color[3] > 0),
            'native dock draws only its outline without a tint surface');
        check(!redrawOwner.fullRedraw, 'dock forces full-frame GTK redraws for its entire lifetime');

        // Closing an unpinned app shrinks the pill without resizing the dock container.
        const [pill, blur] = await new Promise(resolve => {
            const id = global.stage.connect('after-paint', () => {
                global.stage.disconnect(id);
                resolve([dockHolder._background.get_allocation_box(), dockInfo.background.get_allocation_box()]);
            });
            dockHolder._background.set_position(482, 57);
            dockHolder._background.set_size(276, 56);
        });
        check(pill.x1 === 482 && pill.x2 - pill.x1 === 276, 'dock pill did not shrink for the resize test');
        check(blur.x1 === pill.x1 && blur.x2 === pill.x2 && blur.y1 === pill.y1 && blur.y2 === pill.y2,
            `dock blur retained its old bounds on the resized frame (${blur.x1}–${blur.x2}, expected ${pill.x1}–${pill.x2})`);

        // Test actual pixels, not just the presence of a mapped GPU effect.
        // Use a sharp black/white edge behind the dock and hide only its tint.
        // Force a full-stage capture and compare against disabling the effect.
        // Screenshots repaint the scene; parent-cache behavior was separately
        // reproduced and resolved on the user's VM by disabling redirection.
        const edgeX = 620, sampleY = 745;
        const pattern = new St.Widget({x: 0, y: 600, width: 1280, height: 200,
            style: 'background-color: black;'});
        pattern.add_child(new St.Widget({x: edgeX, y: 0, width: 660, height: 200,
            style: 'background-color: white;'}));
        dockHolder.get_parent().insert_child_below(pattern, dockHolder);
        this._objects.push({disable: () => pattern.destroy()});
        dockHolder._background.opacity = 0;
        dockInfo.background.get_effects()[0].queue_repaint();
        await wait();
        const stagePixels = await edgeContrast(edgeX, sampleY);
        dockInfo.background.get_effects()[0].enabled = false;
        dockInfo.background.get_effects()[0].queue_repaint();
        await wait();
        const disabledPixels = await edgeContrast(edgeX, sampleY);
        console.log(`INFINITY_DOCK_BLUR_PIXELS ${JSON.stringify({stagePixels, disabledPixels})}`);
        check(stagePixels.left > 10 && stagePixels.right < 220 &&
            stagePixels.contrast + 60 < disabledPixels.contrast,
        'dock GPU effect does not soften the stage edge, or disabled-effect control is ineffective');
        dockInfo.background.get_effects()[0].enabled = true;
        dockHolder._background.opacity = 255;
        pattern.destroy();
        this._objects.pop();
        dockInfo.background.get_effects()[0].queue_repaint();
        await wait();
        blurController.enabled = false;
        dockInfo.background_group._infinityPanelBackdrop.destroy();
        dockInfo.update_size();
        await wait(); await wait();
        check(dockHolder._background._surfaceLayers?.every(color => color[3] === 0),
            'dock fallback is opaque when its matching blur is unavailable');
        check(dockInfo.background.get_effects().length === 0, 'dock fallback keeps an independent blur');
        dockIntegration.bms_update_size(dockAnimator);
        Dock.prototype._updateTransparenies.call(dockHolder);
        check(!dockInfo.background_group.visible, 'animation reveals an independent fallback blur');
        blurController.enabled = true; await wait(); await wait();
        check(dockInfo.background_group._infinityPanelBackdrop, 'dock did not recover its matching blur');
        dockIntegration.bms_update_size(dockAnimator);
        check(dockInfo.background_group.visible, 'animation hides the recovered blur');

        terminalWindow.minimized = false; pull.sync();
        await wait();
        check(pull.actor.visible && pull.actor.scale_y === .5, 'open terminal did not compact handle');
        await checkGrip();
        terminalWindow.minimized = true; pull.sync();

        iface.set_string('color-scheme', 'prefer-light'); await wait();
        check(monitor.actor.has_style_class_name('light'), 'light mode failed');
        check(pull.light, 'pull handle did not switch to light mode');
        iface.set_string('color-scheme', 'prefer-dark'); await wait();
        check(!monitor.actor.has_style_class_name('light'), 'dark mode failed');
        check(!pull.light, 'pull handle did not switch to dark mode');
        monitor.hide(); check(!monitor._widgetTimer && !monitor._timer, 'hidden strip still polling');

        const raccoon = new Raccoon(metadata('raccoonlauncher@shimafallah.github.io'));
        this._objects.push(raccoon); raccoon.enable();
        raccoon._overlay.open(); check(raccoon._overlay._isOpen, 'Raccoon did not open');
        const launcher = raccoon._overlay;
        await wait();
        const fitsLauncher = () => launcher._glass.mapped && !launcher._glass.reactive &&
            launcher._glass.x === launcher.x && launcher._glass.y === launcher.y &&
            launcher._glass.width === launcher.width && launcher._glass.height === launcher.height;
        check(fitsLauncher() && !launcher._scroll.visible, 'empty launcher glass is misaligned');
        check(launcher._entry.get_accessible(), 'launcher search has no accessible object');
        const entryNode = launcher._entry.get_theme_node();
        check(entryNode.get_border_width(St.Side.TOP) === 0 && entryNode.get_background_color().alpha === 0,
            'launcher focus painted a second frame');
        const emptyHeight = launcher.height;
        await checkBackdrop({parent: Main.uiGroup, actor: launcher._backdrop, pipeline: {effect: launcher._blur}},
            Math.round(launcher.x + launcher.width - 109), Math.round(launcher.y + launcher.height / 2), 'launcher');
        raccoon._overlay._entry.set_text('2+3'); await wait();
        check(fitsLauncher() && launcher.height > emptyHeight, 'launcher blur did not expand with results');
        check(raccoon._overlay._results.some(result => result.name === '5'), 'Raccoon calculator failed');
        raccoon._overlay.close(); check(!raccoon._overlay._grab, 'Raccoon kept modal grab');
        check(!launcher._glass.mapped, 'closed launcher left a blur on screen');

        const {default: Blur} = await import('gi://Blur');
        check(Blur.BlurEffect.list_properties().some(property => property.name === 'corner-radius'), 'native rounded blur unavailable');
        const trayApp = new PanelMenu.Button(0, 'Tray smoke');
        const trayIcon = new St.Icon({icon_name: 'edit-paste-symbolic', style_class: 'system-status-icon',
            icon_size: 48, style: 'icon-size: 48px;'});
        trayApp.add_child(trayIcon);
        trayApp.menu.addAction('Test action', () => {});
        Main.panel.addToStatusArea('infinity-tray-smoke', trayApp);
        const extraTrayApps = [1, 2].map(index => {
            const app = new PanelMenu.Button(0, `Tray spacing ${index}`);
            const glyph = new St.Icon({icon_name: 'view-grid-symbolic', style_class: 'system-status-icon'});
            app._trayGlyph = glyph;
            if (index === 1) {
                const nested = new St.BoxLayout({style_class: 'panel-status-menu-box'});
                nested.add_child(glyph);
                app.add_child(nested);
            } else app.add_child(glyph);
            Main.panel.addToStatusArea(`infinity-tray-spacing-${index}`, app);
            return app;
        });
        let tray = new UserTray();
        this._objects.push({disable: () => { tray?.destroy(); trayApp.destroy(); extraTrayApps.forEach(app => app.destroy()); }});
        await wait();
        const entry = tray._entries.get(trayApp);
        check(entry && entry.wrapper.get_parent() === tray._icons, 'tray app was not moved');
        // AppIndicator re-registers the same live actor when its panel placement changes.
        delete Main.panel.statusArea[entry.role];
        Main.panel.addToStatusArea(entry.role, trayApp);
        await wait();
        check(trayApp.container.get_parent() === entry.wrapper && entry.wrapper.get_parent() === tray._icons,
            're-registered tray icon escaped the Quick Settings row');
        const quick = Main.panel.statusArea.quickSettings;
        // Headless CI has no audio device, so the output slider is normally
        // invisible and has no meaningful allocation. Show it for layout checks.
        const output = quick._volumeOutput.quickSettingsItems[0];
        const outputVisible = output.visible;
        output.show();
        quick.menu.open(); await wait();
        const [iconWidth, iconHeight] = trayIcon.get_transformed_size();
        // StIcon is allocated the whole click target but paints its natural icon
        // centered inside it. Measure that natural size, not the target bounds.
        const [, naturalWidth] = trayIcon.get_preferred_width(-1);
        const [, naturalHeight] = trayIcon.get_preferred_height(-1);
        check(naturalWidth <= 20 && naturalHeight <= 20,
            `tray glyph is oversized: ${naturalWidth}x${naturalHeight}`);
        const [, iconY] = trayIcon.get_transformed_position();
        const [, cellY] = entry.wrapper.get_transformed_position();
        const [cellWidth, cellHeight] = entry.wrapper.get_transformed_size();
        check(Math.abs(cellWidth - cellHeight) <= 1, 'tray cell is not square');
        check(Math.abs(iconY + iconHeight / 2 - cellY - cellHeight / 2) <= 1,
            'tray icon is not vertically centered');
        check(tray._icons.get_children().length === tray._entries.size,
            'tray contains an extra overflow button');
        const cells = [trayApp, ...extraTrayApps].map(app => tray._entries.get(app).wrapper);
        const centers = cells.map(cell => cell.get_transformed_position()[0] + cell.get_transformed_size()[0] / 2);
        check(Math.abs((centers[1] - centers[0]) - (centers[2] - centers[1])) <= 1,
            `tray spacing is unequal: ${centers}`);
        check(centers[1] - centers[0] >= cellWidth,
            'tray cells overlap');
        const glyphs = [trayIcon, ...extraTrayApps.map(app => app._trayGlyph)];
        const glyphCenters = glyphs.map(glyph => glyph.get_transformed_position()[0] + glyph.get_transformed_size()[0] / 2);
        for (let index = 0; index < glyphs.length; index++)
            check(Math.abs(glyphCenters[index] - centers[index]) <= 1,
                `tray glyph is off center inside its cell: ${index}: ${glyphCenters[index]} / ${centers[index]}`);
        check(Math.abs((glyphCenters[1] - glyphCenters[0]) - (glyphCenters[2] - glyphCenters[1])) <= 1,
            'nested clipboard content causes unequal visible glyph spacing');
        extraTrayApps[0].hide(); await wait();
        check(!tray._entries.get(extraTrayApps[0]).wrapper.visible, 'hidden tray app left an empty cell');
        const compactGap = cells[2].get_transformed_position()[0] - cells[0].get_transformed_position()[0];
        check(Math.abs(compactGap - (centers[1] - centers[0])) <= 1, 'hidden tray app leaves a gap');
        extraTrayApps[0].show(); await wait();

        const [groupX] = tray._icons.get_transformed_position();
        const [groupWidth] = tray._icons.get_transformed_size();
        const [sectionX] = tray._section.get_transformed_position();
        const [sectionWidth] = tray._section.get_transformed_size();
        check(Math.abs(groupX + groupWidth / 2 - sectionX - sectionWidth / 2) <= 1,
            'compact tray group is not centered in the row');
        const quickChildren = quick.menu._grid.get_children();
        check(quickChildren.indexOf(tray._section) > quickChildren.indexOf(output),
            'tray grid order is above system volume');
        check(tray._section.get_transformed_position()[1] >
            output.get_transformed_position()[1],
        `tray allocation is above volume: ${tray._section.get_transformed_position()} / ${output.get_transformed_position()}`);
        trayApp.menu.open(); await wait();
        check(quick.menu.isOpen && trayApp.menu.isOpen, 'app menu closed Quick Settings');
        tray._sync(); await wait();
        check(trayApp.menu.isOpen, 'unchanged sync closed app menu');
        trayApp.menu.close();
        tray._openMenu(trayApp, entry); await wait();
        check(tray._context.isOpen, 'tray context menu failed'); tray._context.close();
        tray._setLocation(entry, 'panel');
        check(entry.wrapper.get_parent() === Main.panel._rightBox, 'pin failed');
        tray._setLocation(entry, 'hidden'); check(!entry.wrapper.visible, 'hide failed');
        tray._openMenu(tray._icons); await wait();
        check(tray._context.numMenuItems > 0, 'hidden icon cannot be restored');
        tray._context.close();
        tray._setLocation(entry, 'menu');
        check(entry.wrapper.visible, 'show failed');
        quick.menu.close();
        output.visible = outputVisible;
        tray.destroy(); tray = null;
        check(trayApp.container.get_parent() === Main.panel._rightBox, 'tray disable lost app');
        const updater = new Updater(metadata('infinity-updater@infinityos.org'));
        const cacheDir = GLib.build_filenamev([GLib.get_user_cache_dir(), 'infinityos']);
        GLib.mkdir_with_parents(cacheDir, 0o700);
        GLib.file_set_contents(GLib.build_filenamev([cacheDir, 'updates.json']), JSON.stringify({
            boot_id: 'previous-boot', checked_at: new Date().toISOString(),
            updates: [{kind: 'RPM'}, {kind: 'Flatpak user'}], release: {version: 'stale'},
        }));
        this._objects.push(updater); updater.enable();
        check(Main.panel.statusArea['infinity-updater'], 'updater indicator failed');
        check(!updater._indicator.visible && updater._badge.text === '0' && !updater._notifiedVersion,
            'login displayed cached updates or a release notification before the first check');
        await this._checkMediaControls(wait);
        await this._checkPhonePanel(wait);
        const updaterTray = new UserTray();
        this._objects.push({disable: () => updaterTray.destroy()});
        updaterTray._preferences['infinity-updater'] = 'hidden';
        updaterTray._sync();
        check(updater._indicator.container.get_parent() === Main.panel._rightBox,
            'updater moved away from top bar');
        check(!updater._indicator.visible, 'updater is visible without updates');
        GLib.file_set_contents(updater._stateFile, JSON.stringify({
            boot_id: updater._bootId, checked_at: new Date().toISOString(), updates: [{kind: 'Flatpak user', name: 'smoke'}],
        }));
        updater._refresh();
        check(updater._indicator.visible && updater._badge.visible && updater._badge.text === '1',
            'pending updates do not show the indicator and badge');
        updaterTray._sync();
        check(updater._indicator.visible, 'tray preferences hid pending updates');
        GLib.file_set_contents(updater._stateFile, JSON.stringify({boot_id: updater._bootId, updates: []}));
        updater._refresh();
        check(!updater._indicator.visible && !updater._badge.visible,
            'empty update list left the indicator visible');
        blurController.enabled = false;
        const client = Gio.Subprocess.new(['python3', this.dir.get_child('updater-client.py').get_path()],
            Gio.SubprocessFlags.NONE);
        this._objects.push({disable: () => client.force_exit()});
        await wait(); await wait(); await wait();
        const drawer = global.get_window_actors().find(actor => updater._isUpdater(actor.meta_window));
        check(drawer, 'updater client did not map');
        const readBackdrop = () => {
            const [, bytes] = GLib.file_get_contents(GLib.getenv('INFINITY_SMOKE_BACKDROP_REPORT'));
            return JSON.parse(new TextDecoder().decode(bytes));
        };
        check(!readBackdrop().transparent, 'GTK became transparent before its blur was ready');
        blurController.enabled = true;
        updater._drawerBackdrop.syncAll();
        await wait();
        check(readBackdrop().transparent, 'real updater retained its opaque GTK background over the blur');
        check(redrawOwner.fullRedraw, 'dynamic drawer blur permits clipped repaint artifacts');
        const frame = drawer.meta_window.get_frame_rect();
        const area = Main.layoutManager.getWorkAreaForMonitor(drawer.meta_window.get_monitor());
        check(frame.width === Math.min(460, area.width) && frame.height === area.height, 'updater remained at initial size');
        check(drawer.opacity === 255 && Math.abs(drawer.translation_x) < 1, 'updater did not finish its spring slide');
        drawer.meta_window.move_resize_frame(true, area.x + 20, area.y + 60, 350, 400);
        await wait();
        const anchored = drawer.meta_window.get_frame_rect();
        check(anchored.x === area.x + area.width - frame.width && anchored.y === area.y &&
            anchored.width === frame.width && anchored.height === frame.height,
            'updater could be moved or resized away from its right-hand position');
        const trackedDrawer = Shell.WindowTracker.get_default().get_window_app(drawer.meta_window);
        check(trackedDrawer && excludeFromDock(trackedDrawer), 'drawer appears as a running dock application');
        for (let i = 0; i < 3; i++) {
            updater._toggleDrawer(drawer.meta_window);
            await wait();
            check(drawer.meta_window.minimized, 'hidden drawer did not minimize');
            updater._toggleDrawer(drawer.meta_window);
            await wait(); await wait();
            check(!drawer.meta_window.minimized && drawer.opacity === 255 && Math.abs(drawer.translation_x) < 1,
                'restored drawer is not interactive at its visible position');
            check(excludeFromDock(trackedDrawer), 'restored drawer leaked into the running applications');
        }
        const drawerBackdrop = updater._drawerBackdrop._entries.get(drawer.meta_window);
        check(drawerBackdrop?.backdrop, 'updater has no panel-matched native blur');
        check(drawerBackdrop.container.clip_to_allocation, 'updater blur includes the window shadow');
        check(drawerBackdrop.backdrop.background.width === frame.width &&
            drawerBackdrop.backdrop.background.height === frame.height, 'updater blur does not fill the drawer');
        check(drawer.get_children().indexOf(drawerBackdrop.container) === 0, 'updater blur covers GTK contents');
        // Headless input can clamp virtual pointers to the top edge. Drive the
        // real GTK hover/focus states instead; GTK still submits its production
        // render nodes and Wayland surface damage to the native compositor.
        const inputPath = GLib.getenv('INFINITY_SMOKE_BACKDROP_REPORT').replace(/\.json$/, '.input');
        for (const mode of ['hover', 'focus']) {
            for (let index = 0; index < readBackdrop().buttons.length; index++) {
                GLib.file_set_contents(inputPath, JSON.stringify([index, mode]));
                await wait();
                check(readBackdrop().buttons[index][mode], `GTK did not apply ${mode} to action ${index}`);
                check(redrawOwner.fullRedraw, 'control damage disabled complete-frame blur repaint');
            }
        }
        GLib.file_set_contents(inputPath, JSON.stringify([-1, 'hover']));
        await wait();
        check(readBackdrop().buttons.every(button => !button.hover && !button.focus),
            'GTK retained a hover/focus state after exit');
        blurController.enabled = false; updater._drawerBackdrop.syncAll(); await wait();
        check(!readBackdrop().transparent, 'GTK did not restore its fallback when blur stopped');
        check(!redrawOwner.fullRedraw, 'blur loss left full repaint enabled');
        blurController.enabled = true; updater._drawerBackdrop.syncAll(); await wait();
        check(readBackdrop().transparent, 'GTK did not recover when blur returned');
        updater._drawerBackdrop.detach(drawer.meta_window); await wait();
        check(!readBackdrop().transparent, 'GTK remained transparent after the backdrop was detached');
        check(!redrawOwner.fullRedraw, 'detaching drawer left full repaint enabled');
        // Minimize/restore can leave the overview open on an empty test desktop.
        // Activate the fixture as a terminal launch would before testing its strip.
        Main.activateWindow(drawer.meta_window);
        await wait();
        terminalController._window = drawer.meta_window;
        terminalController._hardware = monitor;
        terminalController._resizeHandle = new St.Widget();
        terminalController._drawerBackdrop = new PanelBackdrop({exportReadiness: false});
        try {
            terminalController._syncResizeHandle();
            await wait();
            const entry = terminalController._drawerBackdrop._entries.get(drawer.meta_window);
            for (const [name, surface] of [["terminal", entry], ["widget strip", entry?.stripSurface]])
                check(surface?.backdrop?.background.is_mapped() && surface.backdrop.background.get_effects().length,
                    `${name} lacks a mapped native blur (window mapped: ${drawer.mapped}, overview: ${Main.overview.visible}, strip visible: ${monitor.actor.visible})`);
            check(monitor.actor.get_children()[0] === entry.stripSurface.container,
                'terminal blur covers the widget strip contents');
            terminalController._closingWindow = drawer.meta_window;
            terminalController._sliding = true;
            terminalController._syncResizeHandle();
            drawer.translation_y = -24;
            await wait();
            check(monitor.actor.translation_y === drawer.translation_y && monitor.actor.mapped &&
                entry.stripSurface?.backdrop?.background.is_mapped(), 'closing slide lost its widget strip or backdrop');
            check(!readBackdrop().transparent, 'terminal claimed updater backdrop readiness');
        } finally {
            drawer.translation_y = 0;
            terminalController._closingWindow = null;
            terminalController._sliding = false;
            terminalController._drawerBackdrop.destroy();
            terminalController._drawerBackdrop = null;
            terminalController._resizeHandle.destroy();
            terminalController._resizeHandle = null;
            terminalController._hardware = null;
            terminalController._window = null;
            monitor.hide();
        }
        updater._drawerBackdrop.attach(drawer.meta_window); await wait();
        check(readBackdrop().transparent, 'GTK did not recover after reattaching the backdrop');
        for (const app of ['Setup', 'Config']) {
            const id = `org.infinityos.${app}`;
            const report = GLib.getenv('INFINITY_SMOKE_BACKDROP_REPORT').replace(/\.json$/, `-${app}.state`);
            const client = Gio.Subprocess.new(['python3', this.dir.get_child('chroma-client.py').get_path(),
                id, report], Gio.SubprocessFlags.NONE);
            this._objects.push({disable: () => client.force_exit()});
            await wait(); await wait(); await wait();
            const found = global.get_window_actors().find(actor => actor.meta_window?.get_gtk_application_id() === id);
            const window = found?.meta_window;
            check(window && !updater._drawerBackdrop._entries.has(window),
                `${app} missing or attached to the updater backdrop`);
            Main.activateWindow(window);
            await wait(1150);
            check(window.get_buffer_rect().width > window.get_frame_rect().width &&
                window.get_frame_rect().width < global.stage.width,
                `${app} lacks shadow space outside the window frame`);
            const alpha = () => Number(new TextDecoder().decode(GLib.file_get_contents(report)[1]));
            check(alpha() > .95, `${app} missing focused shadow`);
            if (app === 'Setup') {
                const tracked = Shell.WindowTracker.get_default().get_window_app(window);
                check(tracked?.get_id() === 'infinity-setup.desktop', 'InfinityApps did not match its pinned launcher');
            }
            // Having room in the Wayland buffer does not guarantee GTK
            // paints into it. Measure the actual falloff on a black field.
            const field = new St.Widget({width: global.stage.width, height: global.stage.height,
                style: 'background-color: black;'});
            found.get_parent().insert_child_below(field, found);
            try {
                await wait(200);
                const frame = window.get_frame_rect();
                const image = await stageImage();
                const pixels = image.get_pixels();
                const y = Math.floor(frame.y + frame.height / 2);
                const intensity = x => {
                    const offset = y * image.rowstride + x * image.n_channels;
                    return Math.max(...pixels.slice(offset, offset + 3));
                };
                for (const x of [frame.x - 8, frame.x + frame.width + 8]) {
                    const outer = x + (x < frame.x ? -72 : 72);
                    check(intensity(x) > intensity(outer) + 15, `${app} shadow clipped at x=${x}`);
                }
            } finally {
                field.destroy();
            }
            Main.activateWindow(drawer.meta_window);
            await wait(1150);
            check(alpha() === 0, `${app} kept its shadow after losing focus`);
            client.force_exit(); await wait();
        }
        const panelIndicators = new PanelIndicators();
        this._objects.push({disable: () => panelIndicators.destroy()});
        const powerIcon = Main.panel.statusArea.quickSettings._powerProfiles._indicator;
        powerIcon.show();
        check(!powerIcon.visible, 'power-profile icon reappeared after profile sync');
        const nightLightTile = Main.panel.statusArea.quickSettings._nightLight.quickSettingsItems[0];
        const color = new Gio.Settings({schema_id: 'org.gnome.settings-daemon.plugins.color'});
        for (const enabled of [true, false]) {
            color.set_boolean('night-light-enabled', enabled);
            nightLightTile.show();
            check(!nightLightTile.visible && nightLightTile.checked === enabled,
                'Night Light must stay hidden in Quick Settings while responding to display settings');
        }
        this.disable();
        await this._testDownloadsFan();
        // Isolate virtual input from the geometry, menu and GTK checks above.
        // Hold the real pointer still over a Shell surface. Cursor assets can
        // contain many frames yet still appear static in the running compositor.
        const cursorSurface = new St.Widget({x: 500, y: 300, width: 160, height: 120,
            reactive: true, track_hover: true});
        Main.layoutManager.addTopChrome(cursorSurface);
        const seat = global.stage.get_context().get_backend().get_default_seat();
        const pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        const tracker = global.backend.get_cursor_tracker();
        const previousCursor = global.stage.get_cursor_type();
        for (const type of [Clutter.CursorType.WAIT, Clutter.CursorType.PROGRESS]) {
            const svgCursor = new St.Cursor({backend: global.backend,
                theme_name: 'InfinityOS-Modern-Ice', size: 32, cursor_type: type});
            check(svgCursor.init(null), 'GNOME 51 SVG cursor provider rejected the theme');
        }
        // Native headless sessions have no physical pointer focus. Explicitly
        // keep the Shell cursor selected while exercising its native animation.
        seat.inhibit_unfocus();
        const cursorGrab = Main.pushModal(cursorSurface, {actionMode: Shell.ActionMode.ALL});
        try {
            for (const [name, type] of [['wait', Clutter.CursorType.WAIT], ['progress', Clutter.CursorType.PROGRESS]]) {
                cursorSurface.set_cursor_type(type);
                global.stage.set_cursor_type(type);
                pointer.notify_absolute_motion(GLib.get_monotonic_time(), 580, 350);
                await new Promise(resolve => GLib.timeout_add(GLib.PRIORITY_DEFAULT, 60, () => {
                    resolve(); return GLib.SOURCE_REMOVE;
                }));
                let changes = 0;
                let missingSprite = 0;
                const geometry = new Set();
                const cursorChanged = tracker.connect('cursor-changed', () => {
                    const sprite = tracker.get_sprite();
                    if (!sprite) { missingSprite++; return; }
                    changes++;
                    geometry.add(JSON.stringify([sprite.get_width(), sprite.get_height(), ...tracker.get_hot()]));
                });
                try { await wait(); }
                finally { tracker.disconnect(cursorChanged); }
                console.log(`INFINITY_WAIT_CURSOR ${JSON.stringify({name, changes, missingSprite,
                    hovered: cursorSurface.has_pointer, pointer: global.get_pointer().slice(0, 2),
                    geometry: [...geometry]})}`);
                check(changes >= 15, `${name} cursor frames do not advance with a stationary pointer`);
                check(geometry.size === 1 && geometry.has('[32,32,16,20]'),
                    `${name} cursor changes size/hotspot or uses the wrong theme`);
            }
        } finally {
            global.stage.set_cursor_type(previousCursor);
            Main.popModal(cursorGrab);
            seat.uninhibit_unfocus();
            Main.layoutManager.removeChrome(cursorSurface);
            cursorSurface.destroy();
            pointer.run_dispose();
        }
        // Test the normal client path after releasing the modal Shell test.
        // Do not force the stage cursor or grab input. Headless Mutter hides
        // pointers without physical hardware; retain focus for the virtual seat
        // so GTK receives real Wayland pointer-enter and cursor-shape requests.
        seat.inhibit_unfocus();
        const cursorReport = GLib.getenv('INFINITY_SMOKE_CURSOR_REPORT');
        const cursorMode = cursorReport.replace(/\.json$/, '.mode');
        const cursorClient = Gio.Subprocess.new(['python3', this.dir.get_child('cursor-client.py').get_path()],
            Gio.SubprocessFlags.NONE);
        const clientPointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        try {
            await wait(); await wait();
            const clientWindow = global.get_window_actors().find(actor =>
                actor.meta_window.get_title() === 'Infinity cursor playback')?.meta_window;
            check(clientWindow, 'GTK cursor test window did not map');
            // Closing the updater fixture can reveal GNOME's overview. Use
            // normal application activation, which also dismisses that overview.
            Main.activateWindow(clientWindow);
            await wait();
            check(Main.modalCount === 0, `a Shell modal leaked into the GTK cursor test: ${modalActors()}`);
            check(clientWindow.get_client_type() === Meta.WindowClientType.WAYLAND,
                'cursor fixture is not a native Wayland client');
            const rect = clientWindow.get_frame_rect();
            const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
            const readCursorReport = () => {
                const [, bytes] = GLib.file_get_contents(cursorReport);
                return JSON.parse(new TextDecoder().decode(bytes));
            };
            for (const name of ['wait', 'progress']) {
                GLib.file_set_contents(cursorMode, name);
                await wait();
                // Headless virtual pointers can clamp their first motion to y=0.
                clientPointer.notify_absolute_motion(GLib.get_monotonic_time(), x, y);
                seat.warp_pointer(x, y);
                global.stage.queue_redraw();
                await wait();
                clientPointer.notify_absolute_motion(GLib.get_monotonic_time(), x, y);
                seat.warp_pointer(x, y);
                global.stage.queue_redraw();
                await wait();
                const state = readCursorReport();
                console.log(`INFINITY_GTK_CURSOR_FOCUS ${JSON.stringify({state, target: [x, y],
                    pointer: global.get_pointer().slice(0, 2),
                    focus: global.display.focus_window?.get_title()})}`);
                check(state.pointer_here && state.mode === name, 'pointer did not enter the real GTK cursor surface');
                let changes = 0;
                const geometry = new Set();
                const changed = tracker.connect('cursor-changed', () => {
                    changes++;
                    const sprite = tracker.get_sprite();
                    if (sprite) geometry.add(JSON.stringify([
                        sprite.get_width(), sprite.get_height(), ...tracker.get_hot()]));
                });
                try { await wait(); }
                finally { tracker.disconnect(changed); }
                console.log(`INFINITY_GTK_WAIT_CURSOR ${JSON.stringify({name, changes, geometry: [...geometry]})}`);
                check(changes >= 15, `normal GTK ${name} cursor does not animate without a Shell grab`);
                check(geometry.size <= 1 && (!geometry.size || geometry.has('[32,32,16,20]')),
                    `GTK ${name} cursor uses the wrong theme or changes geometry`);
            }
            await this._testDesktopCorner(clientPointer, clientWindow, wait);
        } finally {
            cursorClient.force_exit();
            clientPointer.run_dispose();
            seat.uninhibit_unfocus();
        }
        const security = new SecurityIndicator(metadata('infinity-security@infinityos.org'));
        security.enable();
        try {
            check(!security._widget.visible, 'lock-screen security indicator must stay hidden in user session mode');
            security._isLockscreenActive = () => true;
            GLib.file_set_contents(security._statePath, JSON.stringify({status: 'pending'}));
            try {
                security._onSessionStateChanged();
                await wait();
                check(security._widget.visible && security._widget.opacity === 255 &&
                      security._label.text === 'Scan pending' && !security._spinnerBadge.visible,
                    'lock-screen security indicator did not animate in to pending state on unlock-dialog');
                const primary = Main.layoutManager.primaryMonitor;
                check(security._widget.x > primary.x + primary.width / 2 &&
                      security._widget.y > primary.y + primary.height / 2,
                    'lock-screen security indicator is not anchored at the bottom-right');
                GLib.file_set_contents(security._statePath, JSON.stringify({
                    status: 'scanning', lockscreen_scanning: true, paused: false, percent: 5, threats_count: 0,
                }));
                security._refreshState();
                check(security._label.text === 'Scanning (5%)' && security._spinnerBadge.visible &&
                      Boolean(security._spinnerIcon.get_transition('infinity-spin')) &&
                      Boolean(security._dimVeil),
                    'lock-screen security indicator did not show Scanning (5%), continuous spinner, and dim veil');
                await this._checkLockscreenWake(security, seat, wait);
                GLib.file_set_contents(security._statePath, JSON.stringify({
                    automatic_state: 'power', lockscreen_scanning: true, paused: true, percent: 35,
                }));
                security._refreshState();
                check(security._label.text.includes('Waiting for power') &&
                      security._label.text.includes('35%') && !security._spinnerBadge.visible &&
                      !security._wantInhibit && !security._dimVeil,
                    'paused lock-screen scan did not restore normal sleep and dimming');
            } finally {
                delete security._isLockscreenActive;
                security._onSessionStateChanged();
                await wait();
            }
            check(!security._widget.visible && security._widget.opacity === 0 &&
                  !security._spinnerBadge.visible && !security._dimVeil,
                'unlocking did not animate out lock-screen security indicator or clear dim veil');
        } finally {
            security.disable();
        }
        console.log('INFINITY_SMOKE_PASS');
    }

    async _checkLockscreenWake(security, seat, wait) {
        const entry = new St.Entry({can_focus: true, x: 100, y: 100, width: 200});
        entry.clutter_text.set_password_char('•');
        Main.uiGroup.add_child(entry);
        const grab = Main.pushModal(entry, {actionMode: Shell.ActionMode.UNLOCK_SCREEN});
        const keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        const pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        try {
            entry.clutter_text.grab_key_focus();
            for (const device of [keyboard, pointer]) {
                for (let i = 0; i < 16 && !security._dimVeil.opacity; i++)
                    await wait();
                check(security._dimVeil.opacity > 0, 'lock screen did not dim while idle');
                if (device === keyboard) {
                    keyboard.notify_keyval(GLib.get_monotonic_time(), Clutter.KEY_a, Clutter.KeyState.PRESSED);
                    keyboard.notify_keyval(GLib.get_monotonic_time(), Clutter.KEY_a, Clutter.KeyState.RELEASED);
                } else {
                    pointer.notify_absolute_motion(GLib.get_monotonic_time(), 280, 180);
                }
                await wait();
                check(security._dimVeil.opacity === 0, 'input did not brighten the grabbed lock-screen surface');
                check(entry.get_text() === 'a', 'the first typed character must reach the focused password field once');
            }
        } finally {
            Main.popModal(grab);
            entry.destroy();
            keyboard.run_dispose();
            pointer.run_dispose();
        }
    }

    async _checkPhonePanel(wait) {
        const uuid = 'gsconnect-panel@infinityos.org';
        // Exercise the Fedora package's actual widget and Gio.Menu dispatch.
        // The target action belongs to this test, so no phone or network is needed.
        const {Indicator} = await import(
            'file:///usr/share/gnome-shell/extensions/gsconnect@andyholmes.github.io/shell/device.js');
        const device = new St.Label({text: 'Test phone'});
        device.name = 'Test phone';
        device.icon_name = 'smartphone-symbolic';
        device.action_group = new Gio.SimpleActionGroup();
        const action = new Gio.SimpleAction({name: 'share', parameter_type: new GLib.VariantType('s')});
        let received;
        action.connect('activate', (_action, target) => { received = target.get_string()[0]; });
        device.action_group.add_action(action);
        device.menu = new Gio.Menu();
        const share = Gio.MenuItem.new('Share', null);
        share.set_icon(Gio.ThemedIcon.new('document-send-symbolic'));
        share.set_action_and_target_value('device.share', new GLib.Variant('s', 'test target'));
        device.menu.append_item(share);
        const storage = new Gio.Menu();
        storage.append_item(share);
        const drive = Gio.MenuItem.new_submenu('Storage', storage);
        drive.set_icon(Gio.ThemedIcon.new('folder-symbolic'));
        device.menu.append_item(drive);
        // A software-rendered Shell may need several frames to finish the
        // signal-driven handoff between the offline button and the device.
        const expectIndicator = async (ready, message) => {
            for (let attempt = 0; attempt < 4 && !ready(); attempt++)
                await wait();
            check(ready(), message);
        };
        const role = '/org/gnome/Shell/Extensions/GSConnect/Device/test_phone';
        const tray = new UserTray();
        tray._preferences[role] = 'menu';
        const phone = new Indicator({device});
        const quick = Main.panel.statusArea.quickSettings;
        const Toggle = GObject.registerClass({GTypeName: 'GSConnectServiceIndicator'}, class extends St.Button {});
        const toggle = new Toggle();
        toggle.settings = new Gio.Settings({schema_id: 'org.gnome.Shell.Extensions.GSConnect'});
        const original = toggle.settings.get_boolean('show-indicators');
        try {
            quick.menu.addItem(toggle);
            toggle.settings.set_boolean('show-indicators', true);
            check(Main.extensionManager.enableExtension(uuid), 'could not enable InfinityOS Phone Panel');
            await wait();
            const waiting = () => Main.panel.statusArea['infinity-phone-connect'];
            check(waiting()?.mapped && waiting().container.get_next_sibling() === Main.panel.statusArea['infinity-updater'].container,
                'no accessible phone indicator before the first device connected');
            const spinner = waiting().get_first_child().get_children().find(actor =>
                actor.has_style_class_name?.('infinity-phone-spinner'));
            check(spinner?.mapped && spinner.content, 'waiting phone has no active spinner');
            waiting().menu.open();
            await wait();
            check(waiting().menu.numMenuItems === 2, 'offline indicator has no settings action');
            Main.panel.addToStatusArea(role, phone);
            await expectIndicator(() => !waiting(), 'duplicate phone indicator after connection');
            phone.hide();
            await expectIndicator(() => waiting()?.mapped, 'disconnect hid the only phone indicator');
            phone.show();
            await expectIndicator(() => !waiting(), 'reconnect left the offline indicator in the panel');
            check(!toggle.visible, 'GSConnect tile duplicated the phone in Quick Settings');
            check(phone.container.get_parent() === Main.panel._rightBox &&
                phone.container.get_next_sibling() === Main.panel.statusArea['infinity-updater'].container,
                'GSConnect was moved away from the system indicators');
            const seat = global.stage.get_context().get_backend().get_default_seat();
            seat.inhibit_unfocus();
            const pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
            try {
                const click = async actor => {
                    const [left, top] = actor.get_transformed_position();
                    const x = left + actor.width / 2, y = top + actor.height / 2;
                    pointer.notify_absolute_motion(GLib.get_monotonic_time(), x, y);
                    seat.warp_pointer(x, y);
                    await wait();
                    pointer.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.PRESSED);
                    pointer.notify_button(GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, Clutter.ButtonState.RELEASED);
                    await wait();
                };
                await click(phone);
                check(phone.menu.isOpen && !quick.menu.isOpen, 'phone click did not open its own popup');
                const button = phone.menu.firstMenuItem._getMenuItems().at(-1).box.get_first_child();
                check(button.mapped && button.width >= 48 && button.child.width >= 26,
                    'GSConnect action icon or click target was too small');
                const storageButton = button.get_next_sibling();
                const tiles = button.get_parent();
                check(tiles.layout_manager instanceof Clutter.GridLayout &&
                    button.child.get_last_child().text === 'Share', 'phone actions lack their labeled grid');
                device.action_group.lookup_action('share').enabled = false;
                check(!button.visible && tiles.layout_manager.get_child_meta(tiles, storageButton).left_attach === 0,
                    'disabled phone action left a hole in the grid');
                device.action_group.lookup_action('share').enabled = true;
                await click(storageButton);
                check(storageButton.submenu.actor.mapped &&
                    storageButton.submenu.actor.get_theme_node().get_background_color().alpha === 0,
                    'storage submenu paints a second background');
                await click(storageButton);
                await click(button);
                check(received === 'test target' && !phone.menu.isOpen, 'phone action did not dispatch from its popup');
            } finally {
                pointer.run_dispose();
                seat.uninhibit_unfocus();
            }
            toggle.settings.set_boolean('show-indicators', false);
            check(toggle.visible, 'explicit GSConnect list mode was hidden');
        } finally {
            Main.extensionManager.disableExtension(uuid);
            toggle.settings.set_boolean('show-indicators', original);
            toggle.destroy();
            phone.destroy();
            device.destroy();
            tray.destroy();
        }
    }

    async _checkLockPlayer(wait) {
        const dialog = new UnlockDialog(Main.uiGroup);
        const box = dialog._notificationsBox;
        let local = 0;
        const lock = LockScreenPlayer.attach(dialog);
        try {
            for (let i = 0; i < 6 && !lock.actor.visible; i++)
                await wait();
            check(lock.actor.visible && !lock._devices.visible, 'a single phone needs no device selector');
            check(lock._title.text.includes('InfinityOS test'), 'missing lock screen track');
            local = Gio.bus_own_name_on_connection(Gio.DBus.session,
                'org.mpris.MediaPlayer2.infinityDesktop', Gio.BusNameOwnerFlags.NONE, null, null);
            for (let i = 0; i < 6 && !lock._devices.visible; i++)
                await wait();
            check(lock._devices.visible && lock._pc.checked, 'PC and GSConnect did not share one lock player');
            check(!box._notificationBox.get_children().some(child => child.visible && child.has_style_class_name('media-message')),
                'stock lock screen player still visible');
            lock._phone.emit('clicked', 1);
            const phone = lock._player;
            check(phone._busName.includes('.GSConnect.') && lock._phone.checked, 'phone selection did not stick');
            lock._play.emit('clicked', 1);
            for (let i = 0; i < 6 && phone.status !== 'Paused'; i++)
                await wait();
            check(phone.status === 'Paused' && lock._play.child.icon_name === 'media-playback-start-symbolic',
                'lock screen did not pause playback');
            const phoneMessage = box._players.get(phone);
            phoneMessage.hide();
            check(!lock._devices.visible && lock._player !== phone, 'hidden phone metadata leaked onto lock screen');
            const pcMessage = box._players.get(lock._player);
            pcMessage.hide();
            check(!lock.actor.visible && !lock._title.text, 'private track was retained after hiding both sources');
            pcMessage.show();
            phoneMessage.show();
            lock._phone.emit('clicked', 1);
            lock._play.emit('clicked', 1);
            for (let i = 0; i < 6 && phone.status !== 'Playing'; i++)
                await wait();
            check(phone.status === 'Playing', 'lock screen failed to resume');
            Gio.bus_unown_name(local);
            local = 0;
            for (let i = 0; i < 6 && lock._devices.visible; i++)
                await wait();
            check(!lock._devices.visible && lock._player === phone, 'lost sole remaining GSConnect player');
            lock.destroy();
            check(phoneMessage.get_parent() === box._notificationBox &&
                dialog._clock.get_first_child() === dialog._clock._time, 'original lock screen was not restored');
        } finally {
            if (local)
                Gio.bus_unown_name(local);
            lock?.destroy();
            dialog.destroy();
        }
    }

    async _checkMediaControls(wait) {
        const uuid = 'media-controller@infinityos.org';
        const extensionManager = Main.extensionManager;
        const quick = Main.panel.statusArea.quickSettings;
        const tray = new UserTray();
        tray._preferences['infinity-media-controls'] = 'hidden';

        let playback = 'Stopped';
        const metadata = {
            'xesam:title': new GLib.Variant('s', 'InfinityOS test'),
            'xesam:artist': new GLib.Variant('as', ['CI']),
        };
        const service = Gio.DBusExportedObject.wrapJSObject(
            `<node><interface name="org.mpris.MediaPlayer2.Player">
                <method name="PlayPause"/>
                <property name="PlaybackStatus" type="s" access="read"/>
                <property name="Metadata" type="a{sv}" access="read"/>
                <property name="CanPlay" type="b" access="read"/>
                <property name="CanPause" type="b" access="read"/>
                <property name="CanControl" type="b" access="read"/>
            </interface></node>`, {
                PlayPause() {
                    playback = playback === 'Playing' ? 'Paused' : 'Playing';
                    service.emit_property_changed('PlaybackStatus', new GLib.Variant('s', playback));
                },
                get PlaybackStatus() { return playback; },
                get Metadata() { return metadata; },
                CanPlay: true,
                CanPause: true,
                CanControl: true,
            });
        let nameId = 0;
        let exported = false;
        let settings;
        try {
            check(extensionManager.enableExtension(uuid), 'bundled Media Controls could not be enabled');
            for (let attempt = 0; attempt < 8 && !Main.panel.statusArea['infinity-media-controls']; attempt++)
                await wait();
            const media = extensionManager.lookup(uuid).stateObj;
            check(media?._indicator, 'bundled Media Controls did not start');
            settings = media.getSettings();
            check(settings.get_string('panel-position') === 'right', 'media panel default is not right');
            check(!settings.get_boolean('hide-shell-media-controls'), 'native media controls hidden by default');
            const indicator = Main.panel.statusArea['infinity-media-controls'];
            const checkDropdown = () => check(!quick.menu._grid.get_children().some(
                actor => actor.has_style_class_name?.('mc-quick-settings-player')),
                'media controls added a duplicate row to Quick Settings');
            const checkOrder = () => {
                const children = Main.panel._rightBox.get_children();
                const updater = Main.panel.statusArea['infinity-updater'].container;
                check(children.indexOf(indicator.container) < children.indexOf(updater) &&
                    children.indexOf(updater) === children.indexOf(quick.container) - 1,
                    'updater is not between media and system controls');
            };
            checkOrder();
            // Re-enable the updater after media to cover both startup orders.
            const updaterExtension = this._objects.find(object => object instanceof Updater);
            updaterExtension.disable();
            updaterExtension.enable();
            checkOrder();
            checkDropdown();

            check(!indicator.container.visible, 'media panel visible without a player after enable');

            service.export(Gio.DBus.session, '/org/mpris/MediaPlayer2');
            exported = true;
            nameId = Gio.bus_own_name_on_connection(Gio.DBus.session,
                'org.mpris.MediaPlayer2.GSConnect.infinitySmoke', Gio.BusNameOwnerFlags.NONE, null, null);
            for (let attempt = 0; attempt < 8 && !media._manager.activePlayer; attempt++)
                await wait();
            check(!indicator.container.visible, 'stopped startup player left the media panel visible');
            const view = Main.panel.statusArea.dateMenu._messageList._messageView;
            const phone = () => view._mediaSource.players.find(player =>
                player._busName === 'org.mpris.MediaPlayer2.GSConnect.infinitySmoke');
            const card = () => view._playerToMessage.get(phone());
            for (let attempt = 0; attempt < 8 && !phone(); attempt++)
                await wait();
            check(phone() && !card(), 'stopped phone session left a stale card under the clock');
            playback = 'Playing';
            service.emit_property_changed('PlaybackStatus', new GLib.Variant('s', playback));
            for (let attempt = 0; attempt < 8 && !indicator.container.visible; attempt++)
                await wait();
            check(media._manager.activePlayer?.displayTitle === 'InfinityOS test', 'panel media metadata did not load');
            check(indicator.container.visible && indicator.container.get_parent() === Main.panel._rightBox,
                'tray preferences hid or moved the media panel indicator');

            const {MediaPage} = await import('../wack-shell@rinzler69-wastaken.github.com/gameOverlay/media.js');
            const host = new St.BoxLayout();
            const gameMedia = new MediaPage(host, () => {}, false);
            try {
                for (let i = 0; i < 8 && !gameMedia._player; i++) await wait();
                check(gameMedia._title.text === 'InfinityOS test' && gameMedia._play.reactive &&
                    !gameMedia._volumeRow.visible, 'GameHub media metadata or capabilities missing');
                for (const status of ['Paused', 'Playing']) {
                    gameMedia._play.emit('clicked', 1);
                    for (let i = 0; i < 8 && gameMedia._state.text !== status; i++) await wait();
                    check(playback === status && gameMedia._state.text === status, 'GameHub transport failed');
                }
            } finally {
                gameMedia.destroy();
                host.destroy();
            }
            const viewport = indicator._label;
            const adj = viewport.hadjustment;
            for (let attempt = 0; attempt < 8 && (!viewport.mapped || !adj.page_size); attempt++)
                await wait();
            const width = viewport.width;
            check(viewport.mapped && adj.page_size > 0, 'media title never received a panel allocation');
            check(indicator._playerIcon.gicon.get_file()?.get_basename() === 'phone-symbolic.svg',
                'phone playback is missing its symbolic handset');
            check(adj.upper <= adj.page_size, 'a short track title overflowed');
            const setTrack = async title => {
                metadata['xesam:title'] = new GLib.Variant('s', title);
                service.emit_property_changed('Metadata', new GLib.Variant('a{sv}', metadata));
                for (let attempt = 0; attempt < 8 && !viewport.accessible_name?.includes(title); attempt++)
                    await wait();
                check(viewport.accessible_name?.includes(title), 'MPRIS title did not reach the media panel');
                await wait();
            };
            await setTrack('A long track title with enough words to scroll beyond the panel viewport');
            check(viewport.width === width, `media title changed the panel width from ${width} to ${viewport.width}`);
            const motion = St.Settings.get();
            if (motion.enable_animations && motion.reduced_motion !== St.ReducedMotion.REDUCE) {
                check(adj.upper > adj.page_size, `long title failed to overflow: ${adj.upper} / ${adj.page_size}`);
                check(viewport.get_effect('fade'), 'media title is missing its edge fade');
                for (let attempt = 0; attempt < 8 && adj.value === 0; attempt++)
                    await wait();
                check(adj.value > 0, 'long track title did not scroll');
            } else {
                check(adj.value === 0 && !adj.get_transition('value'), 'media title ignored reduced motion');
            }
            await setTrack('InfinityOS test');
            check(viewport.width === width && adj.value === 0 && !adj.get_transition('value'),
                'short title did not settle in the same viewport');

            quick.menu.open();
            await wait();
            checkDropdown();
            indicator._playButton.emit('clicked', 1);
            for (let attempt = 0; attempt < 8 && media._manager.activePlayer?.status !== 'Paused'; attempt++)
                await wait();
            check(playback === 'Paused' && indicator._playButton.child.gicon.get_file().get_basename() === 'playback-start-symbolic.svg',
                'the top-bar control did not pause playback and offer resume');
            check(indicator.container.visible && indicator.container.get_parent() === Main.panel._rightBox,
                'pausing hid or moved the top-bar indicator');
            checkDropdown();
            indicator._playButton.emit('clicked', 1);
            for (let attempt = 0; attempt < 8 && media._manager.activePlayer?.status !== 'Playing'; attempt++)
                await wait();
            check(playback === 'Playing' && indicator.container.visible, 'the top-bar control did not resume playback');
            settings.set_string('panel-position', 'far-right');
            await wait();
            check(indicator.container.get_parent() === Main.panel._rightBox, 'panel placement did not apply');
            checkDropdown();

            quick.menu.close();
            await this._checkLockPlayer(wait);
            check(card() && !card()._header.closeButton.visible, 'missing active phone controls');
            const changeStatus = async status => {
                playback = status;
                service.emit_property_changed('PlaybackStatus', new GLib.Variant('s', status));
                for (let i = 0; i < 6 && phone()?.status !== status; i++)
                    await wait();
                check(phone()?.status === status, 'phone playback change did not reach the clock');
            };
            await changeStatus('Stopped');
            check(card()?._header.closeButton.visible, 'stopped phone card cannot be dismissed');
            card()._header.closeButton.emit('clicked', 1);
            check(!card(), 'dismiss left the phone player in the clock');
            await changeStatus('Playing');
            check(card() && !card()._header.closeButton.visible, 'resume did not restore phone controls');
            settings.set_boolean('hide-shell-media-controls', true);
            await wait();
            check(!card(), 'hidden media controls still appear under the clock');
            settings.set_boolean('hide-shell-media-controls', false);
            await wait();
            check(card(), 'unhiding media controls lost the active phone');
            await changeStatus('Stopped');
            Gio.bus_unown_name(nameId);
            nameId = 0;
            for (let attempt = 0; attempt < 8 && indicator.container.visible; attempt++)
                await wait();
            for (let i = 0; i < 6 && phone(); i++)
                await wait();
            check(!indicator.container.visible && !phone() && !view._playerToMessage.size,
                'closed player left stale media controls');
        } finally {
            quick.menu.close();
            settings?.reset('panel-position');
            settings?.reset('hide-shell-media-controls');
            if (nameId)
                Gio.bus_unown_name(nameId);
            if (exported)
                service.unexport();
            extensionManager.disableExtension(uuid);
            tray.destroy();
        }
    }

    disable() {
        for (const object of this._objects.reverse()) object.disable();
        this._objects = [];
    }
}
