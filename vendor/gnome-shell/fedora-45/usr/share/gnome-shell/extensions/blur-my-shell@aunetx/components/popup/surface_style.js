export const PopupBlurSurfaceStyle = class PopupBlurSurfaceStyle {
    constructor(surface) {
        this.surface = surface;
        this.original_target_style = null;
        this.target_style_set = false;
    }

    capture_target_style() {
        this.original_target_style = this.surface.target ? this.surface.target.get_style() : null;
    }

    update_target_style() {
        if (
            !this.surface.target.set_style
            || !this.surface.settings.popup.OVERRIDE_BACKGROUND
        ) {
            this.restore_target_style();
            return;
        }

        if (
            this.has_style_class(this.surface.target, 'bms-keyboard-surface')
        )
            return;

        // Tint only the banner that owns a blur, independent of the global
        // popup color scheme and the notification's source application.
        if (this.surface.is_notification_surface()) {
            if (this.surface.settings.popup.PRESERVE_SHELL_THEME)
                this.surface.target.add_style_class_name('bms-notification-blur');
            else
                this.surface.target.remove_style_class_name('bms-notification-blur');
        }

        const base_style = this.original_target_style ?? '';
        const separator = base_style.trim() && !base_style.trim().endsWith(';') ? '; ' : '';

        this.surface.target.set_style(
            `${base_style}${separator}border-radius: ${this.surface.get_corner_radius()}px;`
        );
        this.target_style_set = true;
    }

    restore_target_style() {
        if (!this.target_style_set || !this.surface.target.set_style)
            return;

        if (this.surface.is_notification_surface())
            this.surface.target.remove_style_class_name('bms-notification-blur');
        this.surface.target.set_style(this.original_target_style);
        this.target_style_set = false;
    }

    has_any_style_class(actor, style_classes) {
        return style_classes.some(style_class => this.has_style_class(actor, style_class));
    }

    has_style_class(actor, style_class) {
        if (!actor)
            return false;

        if (actor.has_style_class_name)
            return actor.has_style_class_name(style_class);

        if (actor.get_style_class_name)
            return (actor.get_style_class_name() ?? '').split(/\s+/).includes(style_class);

        return false;
    }
};
