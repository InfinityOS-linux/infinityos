import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

const POWER_OFF = 'ConfirmedShutdown';
const RESTART = 'ConfirmedReboot';
// GNOME end-session dialog types: shutdown, restart, and restart to install updates.
const CONFIRMATION_BY_TYPE = {1: POWER_OFF, 2: RESTART, 3: RESTART};

function hasFiles() {
    if (GLib.get_user_name() === 'liveuser') return false;
    const folder = Gio.File.new_for_path(`/home/.infinityos-ramdrives/${new Gio.Credentials().get_unix_user()}`);
    let children;
    try {
        const info = folder.query_info('standard::type', Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, null);
        if (info.get_file_type() !== Gio.FileType.DIRECTORY) return true;
        children = folder.enumerate_children('standard::name', Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, null);
        return children.next_file(null) !== null;
    } catch (error) {
        return !error.matches?.(Gio.io_error_quark(), Gio.IOErrorEnum.NOT_FOUND);
    } finally {
        children?.close(null);
    }
}

function runHelper(action) {
    const process = Gio.Subprocess.new(['/usr/libexec/infinityos-ramdrive', action],
        Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
    return new Promise((resolve, reject) => {
        process.communicate_utf8_async(null, null, (source, result) => {
            try {
                const [, , stderr] = source.communicate_utf8_finish(result);
                if (!source.get_successful()) throw new Error(stderr.trim() || 'RAMDrive operation failed.');
                resolve();
            } catch (error) {
                reject(error);
            }
        });
    });
}

export default class RamdriveRestart {
    constructor(dialog = Main.endSessionDialog, occupied = hasFiles, run = runHelper) {
        this.dialog = dialog;
        this.occupied = occupied;
        this.run = run;
        this.active = false;
        this.busy = false;
        this.epoch = 0;
        this.buttons = [];
        this.manager = new InjectionManager();
        const owner = this;
        this.confirm = dialog._confirm;
        this.manager.overrideMethod(dialog, '_updateButtons', original => function (...args) {
            const signal = CONFIRMATION_BY_TYPE[this._type];
            if (signal && owner.occupied()) {
                owner.activate(signal);
                return;
            }
            owner.reset();
            return original.apply(this, args);
        });
        this.manager.overrideMethod(dialog, '_sync', original => function (...args) {
            const result = original.apply(this, args);
            if (owner.active) owner.sync();
            return result;
        });
        this.manager.overrideMethod(dialog, '_startTimer', original => function (...args) {
            if (owner.active) { this._stopTimer(); return; }
            return original.apply(this, args);
        });
        this.manager.overrideMethod(dialog, '_confirm', original => async function (signal) {
            // Catch pending files even if they appeared after the dialog opened.
            if ((signal === POWER_OFF || signal === RESTART) && (owner.active || owner.occupied())) {
                if (!owner.active) owner.activate(signal);
                owner.sync();
                this.open();
                return;
            }
            return original.call(this, signal);
        });
        this.closedId = dialog.connect('closed', () => this.reset());
        this.keyController = new Clutter.KeyController();
        this.keyId = this.keyController.connect('key-press', () => {
            const [, symbol] = this.keyController.get_key();
            if (!this.active || symbol !== Clutter.KEY_Escape)
                return Clutter.EVENT_PROPAGATE;
            if (!this.busy) dialog.cancel();
            return Clutter.EVENT_STOP;
        });
        dialog.dialogLayout.add_action(this.keyController);
    }

    text(english, polish) {
        return GLib.get_language_names().some(language => language.startsWith('pl')) ? polish : english;
    }

    activate(signal) {
        if (this.active) {
            if (this.confirmationSignal === signal) return;
            this.reset();
        }
        this.active = true;
        this.confirmationSignal = signal;
        this.status = '';
        this.dialog._stopTimer();
        this.dialog._stopAltCapture();
        this.dialog._altCapture.enabled = false;
        this.dialog.dialogLayout._dialog.add_style_class_name('infinity-ramdrive-dialog');
        this.dialog.clearButtons();
        this.buttons = [
            this.dialog.addButton({label: signal === POWER_OFF
                ? this.text('Remove & Power Off', 'Usuń i wyłącz')
                : this.text('Remove & Restart', 'Usuń i uruchom ponownie'),
                action: () => { this.prepare('clear'); }}),
            this.dialog.addButton({label: this.text('Save files', 'Zapisz pliki'),
                action: () => { this.prepare('save'); }}),
        ];
        this.buttons[0].add_style_class_name('ramdrive-remove');
        this.buttons[1].add_style_class_name('ramdrive-save');
        this.dialog.setInitialKeyFocus(this.buttons[1]);
    }

    sync() {
        this.dialog._messageDialogContent.title = this.text(
            'Files in RAMDrive', 'Pliki na RAMDrive');
        this.dialog._messageDialogContent.description = this.status || (this.confirmationSignal === POWER_OFF
            ? this.text('Move your files to Saved Files on the desktop or remove them before powering off. Press Esc to cancel.',
                'Przenieś pliki do folderu Saved Files na pulpicie lub usuń je przed wyłączeniem komputera. Naciśnij Esc, aby anulować.')
            : this.text('Move your files to Saved Files on the desktop or remove them before restarting. Press Esc to cancel.',
                'Przenieś pliki do folderu Saved Files na pulpicie lub usuń je przed ponownym uruchomieniem komputera. Naciśnij Esc, aby anulować.'));
    }

    async prepare(action) {
        if (!this.active || this.busy) return;
        const epoch = this.epoch;
        const signal = this.confirmationSignal;
        this.busy = true;
        this.buttons.forEach(button => { button.reactive = button.can_focus = false; });
        this.status = action === 'save'
            ? this.text('Saving files…', 'Zapisywanie plików…')
            : this.text('Removing files…', 'Usuwanie plików…');
        this.sync();
        try {
            await this.run(action);
            if (epoch !== this.epoch) return;
            if (this.occupied()) throw new Error(this.text(
                'RAMDrive still contains files. Check them and try again.',
                'RAMDrive nadal zawiera pliki. Sprawdź je i spróbuj ponownie.'));
            // Let GNOME handle the original action and any pending updates.
            await this.confirm.call(this.dialog, signal);
        } catch (error) {
            if (epoch !== this.epoch) return;
            const stopped = signal === POWER_OFF ? this.text('Power off stopped. ', 'Wyłączanie zatrzymane. ')
                : this.text('Restart stopped. ', 'Restart zatrzymany. ');
            this.status = stopped + error.message;
            this.busy = false;
            this.buttons.forEach(button => { button.reactive = button.can_focus = true; });
            this.sync();
        }
    }

    reset() {
        this.epoch++;
        if (this.active)
            this.dialog.dialogLayout._dialog.remove_style_class_name('infinity-ramdrive-dialog');
        this.active = this.busy = false;
        this.confirmationSignal = null;
        this.buttons = [];
    }

    destroy() {
        if (this.active) this.dialog.cancel();
        this.reset();
        this.manager.clear();
        this.dialog.disconnect(this.closedId);
        this.keyController.disconnect(this.keyId);
        this.dialog.dialogLayout.remove_action(this.keyController);
    }
}
