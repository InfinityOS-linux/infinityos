import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const LAYERS = new Set(['wackPanelBackdrop', 'wackPanelBackdropOverlay', 'wackPanelProximityOverlay']);
const READY_PROPERTIES = ['Ready', 'SetupReady', 'ConfigReady'];
const BACKDROP_INTERFACE = `<node><interface name="org.infinityos.UpdaterBackdrop">
    <property name="Ready" type="b" access="read"/>
    <property name="SetupReady" type="b" access="read"/>
    <property name="ConfigReady" type="b" access="read"/>
</interface></node>`;

function backgroundStyle(actor) {
    const color = actor.get_theme_node().get_background_color();
    const rgba = typeof color.get_red === 'function'
        ? [color.get_red() * 255, color.get_green() * 255, color.get_blue() * 255, color.get_alpha()]
        : [color.red, color.green, color.blue, color.alpha / 255];
    return `background-color: rgba(${rgba.join(',')});`;
}

// Only the backdrop is blurred. GTK's labels, icons and buttons stay sharp.
export class PanelBackdrop {
    constructor({exportReadiness = true} = {}) {
        this._entries = new Map();
        this._ready = new Set();
        if (exportReadiness) {
            this._bus = Gio.DBusExportedObject.wrapJSObject(BACKDROP_INTERFACE, this);
            this._bus.export(Gio.DBus.session, '/org/infinityos/UpdaterBackdrop');
        }
        this._settings = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        this._colorId = this._settings.connect('changed::color-scheme', () => this.syncAll());
        this._extensionId = Main.extensionManager.connect('extension-state-changed', () => this.syncAll());
    }

    get Ready() { return this._ready.has('Ready'); }
    get SetupReady() { return this._ready.has('SetupReady'); }
    get ConfigReady() { return this._ready.has('ConfigReady'); }

    syncReady() {
        if (!this._bus) return;
        const ready = new Set([...this._entries.values()]
            .filter(entry => entry.backdrop && !entry.backdrop.destroyed)
            .map(entry => entry.readyProperty));
        const previous = this._ready;
        this._ready = ready;
        for (const property of READY_PROPERTIES) {
            if (ready.has(property) !== previous.has(property))
                this._bus.emit_property_changed(property, new GLib.Variant('b', ready.has(property)));
        }
    }

    attach(window, readyProperty = 'Ready', strip = null) {
        const actor = window.get_compositor_private();
        if (!actor) return;
        const old = this._entries.get(window);
        if (old?.actor === actor) { this.sync(window); return; }
        this.detach(window);
        const entry = {...this._createSurface(actor), window, actor, strip, signals: [], readyProperty};
        this._entries.set(window, entry);
        for (const signal of ['position-changed', 'size-changed', 'notify::appears-focused'])
            entry.signals.push([window, window.connect(signal, () => this.sync(window))]);
        entry.signals.push([window, window.connect('unmanaged', () => this.detach(window))]);
        entry.signals.push([window, window.connect('notify::minimized', () => {
            if (window.minimized) this.detach(window);
        })]);
        entry.signals.push([actor, actor.connect('destroy', () => this.detach(window))]);
        if (strip) {
            entry.signals.push([actor, actor.connect('notify::translation-y', () => this._followSlide(entry))]);
        }
        this.sync(window);
        // Pipelines update their parameters directly. Poll only while the drawer
        // exists to reconnect after panel/BMS rebuilds and copy changing tints.
        if (!this._timer) this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 500, () => {
            this.syncAll();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _createSurface(actor) {
        const container = new St.Widget({name: 'infinity-updater-backdrop',
            reactive: false, clip_to_allocation: true});
        actor.insert_child_at_index(container, 0);
        const tint = new St.Widget({reactive: false});
        container.add_child(tint);
        return {container, tint, layers: []};
    }

    _destroySurface(surface) {
        surface.backdrop?.destroy();
        surface.container.destroy();
    }

    _suppressWindowDimmer(entry) {
        // Attached-modal WindowDimmer redirects MetaWindowActor into an offscreen
        // FBO without the desktop behind it, breaking BACKGROUND blur.
        const dimmer = entry.actor.get_effect?.('dimmer');
        if (!dimmer) return;
        if (entry.backdrop && !entry.backdrop.destroyed && dimmer.enabled)
            dimmer.enabled = false;
        if (entry.dimmer !== dimmer) {
            if (entry.dimmer && entry.dimmerId)
                entry.dimmer.disconnect(entry.dimmerId);
            entry.dimmer = dimmer;
            entry.dimmerId = dimmer.connect?.('notify::enabled', () => {
                if (this._entries.get(entry.window) === entry &&
                    entry.backdrop && !entry.backdrop.destroyed && dimmer.enabled)
                    dimmer.enabled = false;
            }) ?? 0;
        }
    }

    syncAll() {
        for (const window of this._entries.keys()) this.sync(window);
    }

    sync(window) {
        const entry = this._entries.get(window);
        if (!entry) return;
        const frame = window.get_frame_rect(), buffer = window.get_buffer_rect();
        if (frame.width <= 0 || frame.height <= 0) return;
        const monitorIndex = window.get_monitor() >= 0 ? window.get_monitor() : Main.layoutManager.primaryIndex;
        const monitor = Main.layoutManager.monitors[monitorIndex];
        if (!monitor) return;
        entry.container.set_position(frame.x - buffer.x, frame.y - buffer.y);
        this._paintSurface(entry, frame, monitorIndex, monitor);
        this._suppressWindowDimmer(entry);
        if (entry.strip?.actor.visible) {
            entry.stripSurface ??= this._createSurface(entry.strip.actor);
            // The strip may not have its first allocation yet. Use the same
            // target geometry as HardwareMonitor.sync for the opening frame.
            const height = entry.strip.height;
            this._paintSurface(entry.stripSurface, {x: frame.x, y: frame.y - height,
                width: frame.width, height}, monitorIndex, monitor);
        } else if (entry.stripSurface) {
            this._destroySurface(entry.stripSurface);
            entry.stripSurface = null;
        }
        if (entry.strip) this._followSlide(entry);
        this.syncReady();
    }

    _followSlide(entry) {
        // Static backdrops sample a monitor-sized wallpaper. Keep it in
        // stage coordinates while the two drawer surfaces slide together.
        for (const surface of [entry, entry.stripSurface]) {
            const backdrop = surface?.backdrop;
            if (backdrop?.staticBlur && !backdrop.destroyed)
                backdrop.background.translation_y = -entry.actor.translation_y;
        }
    }

    _paintSurface(entry, frame, monitorIndex, monitor) {
        entry.container.set_size(frame.width, frame.height);
        const blur = global.blur_my_shell?._panel_blur;
        const source = blur?.enabled && blur.createMatchingBackdrop ? blur : null;
        const light = this._settings.get_string('color-scheme') !== 'prefer-dark';
        const key = source ? `${monitorIndex}:${light}:${source.settings.panel.STATIC_BLUR}:${source.settings.panel.PIPELINE}` : '';
        if (source !== entry.source || key !== entry.key || entry.backdrop?.destroyed ||
            (source && !entry.backdrop)) {
            entry.backdrop?.destroy();
            entry.backdrop = null;
            entry.source = source;
            entry.key = key;
            try { entry.backdrop = source?.createMatchingBackdrop(entry.container, monitorIndex, {lightMenu: light}); }
            catch (error) { console.warn(`InfinityOS panel backdrop: ${error}`); }
        }
        const backdrop = entry.backdrop;
        if (backdrop && !backdrop.destroyed) {
            const bg = backdrop.background;
            if (backdrop.staticBlur)
                bg.set_position(monitor.x - frame.x, monitor.y - frame.y + backdrop.offsetY);
            else {
                bg.set_position(0, 0);
                bg.set_size(frame.width, frame.height);
            }
            entry.tint.set_style(light ? 'background-color: rgba(226,222,233,0.82);' : backgroundStyle(Main.panel));
        } else {
            entry.tint.set_style(`background-color: ${light ? '#faf7ff' : '#181624'};`);
        }
        entry.tint.set_size(frame.width, frame.height);
        const layers = !light && backdrop && !backdrop.destroyed
            ? Main.panel.get_children().filter(actor => LAYERS.has(actor.name)) : [];
        while (entry.layers.length > layers.length) entry.layers.pop().destroy();
        layers.forEach((source, index) => {
            let target = entry.layers[index];
            if (!target) {
                target = new St.Widget({reactive: false});
                entry.layers.push(target);
                entry.container.add_child(target);
            }
            // Wallpaper is rendered at the drawer's own stage coordinates by
            // the shared pipeline. Copy only the panel's translucent tints.
            target.set_style(backgroundStyle(source));
            target.opacity = source.opacity;
            target.visible = source.visible;
            target.set_size(frame.width, frame.height);
        });
    }

    detach(window) {
        const entry = this._entries.get(window);
        if (!entry) return;
        this._entries.delete(window);
        if (entry.dimmer && entry.dimmerId) entry.dimmer.disconnect(entry.dimmerId);
        for (const [object, id] of entry.signals) object.disconnect(id);
        if (entry.stripSurface) this._destroySurface(entry.stripSurface);
        this._destroySurface(entry);
        this.syncReady();
        if (!this._entries.size && this._timer) {
            GLib.Source.remove(this._timer);
            this._timer = 0;
        }
    }

    destroy() {
        for (const window of [...this._entries.keys()]) this.detach(window);
        this._settings.disconnect(this._colorId);
        Main.extensionManager.disconnect(this._extensionId);
        this._bus?.unexport();
    }
}
