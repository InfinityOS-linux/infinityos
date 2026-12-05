import Shell from 'gi://Shell';
import Clutter from 'gi://Clutter';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import { PaintSignals } from '../conveniences/paint_signals.js';

const FOLDER_DIALOG_ANIMATION_TIME = 200;

const DIALOGS_STYLES = [
    "appfolder-dialogs-transparent",
    "appfolder-dialogs-light",
    "appfolder-dialogs-dark"
];

let sigma;
let brightness;

const BLUR_RADIUS_PROPERTY = '@effects.appfolder-blur.radius';
const BLUR_BRIGHTNESS_PROPERTY = '@effects.appfolder-blur.brightness';

function stop_blur_animation(dialog) {
    dialog.remove_transition(BLUR_RADIUS_PROPERTY);
    dialog.remove_transition(BLUR_BRIGHTNESS_PROPERTY);
}

function animate_blur(dialog, target, mode) {
    stop_blur_animation(dialog);
    dialog.ease_property(BLUR_RADIUS_PROPERTY, target.radius, {
        duration: FOLDER_DIALOG_ANIMATION_TIME,
        mode,
    });
    dialog.ease_property(BLUR_BRIGHTNESS_PROPERTY, target.brightness, {
        duration: FOLDER_DIALOG_ANIMATION_TIME,
        mode,
    });
}

export const AppFoldersBlur = class AppFoldersBlur {
    // we do not use the effects manager and dummy pipelines here because we
    // really want to manage our sigma value ourself during the transition
    constructor(connections, settings, _) {
        this.connections = connections;
        this.paint_signals = new PaintSignals(connections);
        this.settings = settings;
    }

    enable() {
        this._log("blurring appfolders");

        brightness = this.settings.appfolder.BRIGHTNESS;
        sigma = this.settings.appfolder.SIGMA;

        let appDisplay = Main.overview._overview.controls._appDisplay;

        if (appDisplay._folderIcons.length > 0) {
            this.blur_appfolders();
        }

        this.connections.connect(
            appDisplay, 'view-loaded', _ => this.blur_appfolders()
        );
    }

    blur_appfolders() {
        let appDisplay = Main.overview._overview.controls._appDisplay;

        if (this.settings.HACKS_LEVEL === 1)
            this._log("appfolders hack level 1");

        appDisplay._folderIcons.forEach(icon => {
            icon._ensureFolderDialog();
            const dialog = icon._dialog;
            const blurParams = dialog._isOpen
                ? { radius: sigma * 2, brightness }
                : { radius: 0, brightness: 1 };

            let blur_effect = dialog.get_effect('appfolder-blur');
            if (!blur_effect) {
                blur_effect = new Shell.BlurEffect({
                    name: 'appfolder-blur',
                    ...blurParams,
                    mode: Shell.BlurMode.BACKGROUND,
                });
                dialog.add_effect(blur_effect);
                // Leave folder positioning and animation to GNOME Shell or V-Shell.
                this.connections.connect(dialog, 'open-state-changed', (actor, open) => {
                    const target = open ? { radius: sigma * 2, brightness } : { radius: 0, brightness: 1 };
                    const mode = open ? Clutter.AnimationMode.EASE_OUT_QUAD : Clutter.AnimationMode.EASE_IN_QUAD;
                    animate_blur(actor, target, mode);
                });
            } else {
                stop_blur_animation(dialog);
                blur_effect.set(blurParams);
            }

            DIALOGS_STYLES.forEach(
                style => dialog._viewBox.remove_style_class_name(style)
            );

            if (this.settings.appfolder.STYLE_DIALOGS > 0)
                dialog._viewBox.add_style_class_name(
                    DIALOGS_STYLES[this.settings.appfolder.STYLE_DIALOGS - 1]
                );

            // HACK
            //
            //`Shell.BlurEffect` does not repaint when shadows are under it. [1]
            //
            // This does not entirely fix this bug (shadows caused by windows
            // still cause artifacts), but it prevents the shadows of the panel
            // buttons to cause artifacts on the panel itself
            //
            // [1]: https://gitlab.gnome.org/GNOME/gnome-shell/-/issues/2857

            if (this.settings.HACKS_LEVEL === 1) {
                this.paint_signals.disconnect_all_for_actor(icon._dialog);
                this.paint_signals.connect(icon._dialog, blur_effect);
            } else {
                this.paint_signals.disconnect_all();
            }
        });
    };

    set_sigma(s) {
        sigma = s;
        if (this.settings.appfolder.BLUR)
            this.update_blur_effects({ radius: sigma * 2 });
    }

    set_brightness(b) {
        brightness = b;
        if (this.settings.appfolder.BLUR)
            this.update_blur_effects({ brightness });
    }

    update_blur_effects(params) {
        const appDisplay = Main.overview._overview.controls._appDisplay;
        appDisplay._folderIcons.forEach(icon => {
            if (!icon._dialog?._isOpen)
                return;

            stop_blur_animation(icon._dialog);
            icon._dialog.get_effect('appfolder-blur')?.set(params);
        });
    }

    disable() {
        this._log("removing blur from appfolders");

        let appDisplay = Main.overview._overview.controls._appDisplay;
        this.paint_signals.disconnect_all();

        appDisplay._folderIcons.forEach(icon => {
            if (icon._dialog) {
                stop_blur_animation(icon._dialog);
                icon._dialog.remove_effect_by_name("appfolder-blur");
                DIALOGS_STYLES.forEach(
                    s => icon._dialog._viewBox.remove_style_class_name(s)
                );
            }
        });

        this.connections.disconnect_all();
    }

    _log(str) {
        if (this.settings.DEBUG)
            console.log(`[Blur my Shell > appfolders]   ${str}`);
    }
};
