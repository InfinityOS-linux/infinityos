import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import Shell from 'gi://Shell';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Stopwatch, Countdown, networkCounters, networkRate} from './monitor-model.mjs';

const pl = GLib.get_language_names()[0].startsWith('pl');
const tr = (en, polish) => pl ? polish : en;
export const widgetChoices = [
    {id: 'widget:stopwatch', label: tr('Stopwatch', 'Stoper'), icon: 'preferences-system-time-symbolic'},
    {id: 'widget:timer', label: tr('Timer', 'Minutnik'), icon: 'alarm-symbolic'},
    {id: 'widget:pomodoro', label: 'Pomodoro', icon: 'appointment-soon-symbolic'},
    {id: 'widget:network', label: tr('Network', 'Sieć'), icon: 'network-transmit-receive-symbolic'},
    {id: 'widget:battery', label: tr('Battery', 'Bateria'), icon: 'battery-symbolic'},
    {id: 'widget:clock', label: tr('World clock', 'Zegar strefowy'), icon: 'preferences-system-time-symbolic'},
    {id: 'widget:weather', label: tr('Weather', 'Pogoda'), icon: 'weather-few-clouds-symbolic'},
];

// Shell's addSettingsAction retains menu items after removeAll. These popups
// are rebuilt for each tile, so keep the action scoped to the current menu.
export function addAppAction(menu, title, desktop) {
    const app = Shell.AppSystem.get_default().lookup_app(desktop);
    if (app && Main.sessionMode.allowSettings)
        menu.addAction(title, () => app.activate());
}

export class MonitorWidgets {
    constructor(changed, settings) {
        this.settings = settings;
        this._alive = true;
        this._cancel = new Gio.Cancellable();
        this._alarms = new Map();
        this._selected = new Set();
        this.timers = {'widget:timer': new Countdown(() => GLib.get_monotonic_time() / 1000000),
            'widget:pomodoro': new Countdown(() => GLib.get_monotonic_time() / 1000000, true)};
        this.stopwatch = new Stopwatch(() => GLib.get_monotonic_time() / 1000000);
        // Reuse Shell's client: it owns location permissions, Weather settings and network requests.
        this.weather = Main.panel.statusArea.dateMenu?._weatherItem?._weatherClient ?? null;
        this._changed = changed;
        this._weatherId = this.weather?.connect('changed', changed);
        this._lastWeatherUpdate = -Infinity;
    }

    read(id) {
        const choice = widgetChoices.find(item => item.id === id);
        if (id === 'widget:stopwatch') {
            const running = this.stopwatch.running;
            return {...choice, text: this.stopwatch.text,
                detail: this.stopwatch.count ? tr('Lap', 'Okrążenie') + ' ' + this.stopwatch.count : choice.label,
                tone: running ? 'amber' : 'muted'};
        }
        if (this.timers[id]) {
            const timer = this.timers[id];
            const tone = !timer.running ? (timer.seconds > 0 ? 'accent' : 'muted')
                : timer.phase === 'break' ? 'green' : 'amber';
            let detail = timer.seconds ? choice.label : tr('Finished', 'Koniec');
            if (timer.pomodoro) {
                if (timer.phase === 'work')
                    detail = `${tr('Focus', 'Praca')} · ${timer.rounds % 4 + 1}/4`;
                else
                    detail = timer.longBreak ? tr('Long break', 'Długa przerwa') : tr('Break', 'Przerwa');
            }
            return {...choice, text: timer.text, detail,
                scale: {mode: 'bar', ratio: Math.min(1, timer.seconds / timer.duration), tone, active: timer.running}};
        }
        if (id === 'widget:clock') {
            const zone = this.settings.get_string('monitor-timezone');
            const timezone = GLib.TimeZone.new_identifier(zone);
            const now = timezone ? GLib.DateTime.new_now(timezone) : null;
            const twelve = this.settings.get_boolean('monitor-clock-12h');
            const seconds = this.settings.get_boolean('monitor-clock-seconds');
            const format = (twelve ? '%l:%M' : '%H:%M') + (seconds ? ':%S' : '') + (twelve ? ' %p' : '');
            return {...choice, text: now ? now.format(format).trim() : '—',
                detail: zone.split('/').at(-1).replaceAll('_', ' '), date: now?.format('%a, %e %b %Y'),
                tone: now ? 'accent' : 'muted'};
        }
        if (id === 'widget:network') {
            const rate = this._rate;
            const mib = rate && Math.max(rate.rx, rate.tx) >= 1048576;
            const divisor = mib ? 1048576 : 1024;
            const format = bytes => bytes > 0 && bytes / divisor < 0.1 ? '<0.1'
                : (bytes / divisor).toFixed(mib || (bytes > 0 && bytes < divisor) ? 1 : 0);
            // Paired tracks show each direction's share of current throughput.
            const total = rate ? rate.rx + rate.tx : 0;
            const tone = total ? 'green' : 'muted';
            return {...choice, text: rate ? `↓${format(rate.rx)} ↑${format(rate.tx)}` : '—',
                detail: mib ? 'MiB/s' : 'KiB/s', rx: rate && format(rate.rx), tx: rate && format(rate.tx),
                tone, scale: {mode: 'network', tone, ratio: total ? rate.rx / total : 0,
                    upload: total ? rate.tx / total : 0}};
        }
        if (id === 'widget:battery') {
            const property = name => this._battery?.get_cached_property(name)?.deepUnpack();
            const present = property('IsPresent');
            const percentage = property('Percentage');
            const state = property('State');
            const charging = state === 1;
            const seconds = charging ? property('TimeToFull') : state === 2 ? property('TimeToEmpty') : 0;
            const valid = Boolean(present && Number.isFinite(percentage));
            const text = present === false ? tr('No battery', 'Brak baterii') :
                valid ? `${Math.round(percentage)}%` : '—';
            const tone = !valid ? 'muted' : charging ? 'green' : percentage <= 12 ? 'red' : percentage <= 25 ? 'amber' : 'accent';
            return {...choice, text, charging,
                icon: property('IconName') || choice.icon,
                detail: present && state === 4 ? tr('Fully charged', 'Naładowana') :
                    present && Number.isFinite(seconds) && seconds > 0 ? `${Math.floor(seconds / 3600)}h ${Math.floor(seconds / 60) % 60}m` :
                    present ? (charging ? tr('Charging', 'Ładowanie') : tr('Time unavailable', 'Brak szacunku')) : tr('Unavailable', 'Niedostępna'),
                scale: {mode: 'bar', ratio: valid ? Math.max(0, Math.min(1, percentage / 100)) : 0, tone, active: Boolean(valid && charging)}};
        }
        const client = this.weather;
        let text = tr('Unavailable', 'Niedostępna');
        let detail = tr('GNOME Weather not installed', 'Brak GNOME Weather');
        let icon = choice.icon;
        let valid = false;
        if (client?.available) {
            detail = tr('Choose a location in Weather', 'Wybierz lokalizację w Pogodzie');
            if (client.hasLocation) {
                detail = client.info.get_location()?.get_name() ?? choice.label;
                if (client.info.is_valid()) {
                    text = client.info.get_temp();
                    icon = client.info.get_symbolic_icon_name() || icon;
                    valid = true;
                } else text = client.loading ? tr('Loading…', 'Wczytywanie…') : tr('No data', 'Brak danych');
            }
        }
        const caption = valid ? detail : client?.available && !client.hasLocation
            ? tr('Set location', 'Wybierz lokalizację') : choice.label;
        return {...choice, text, detail, caption, icon, hasTemperature: valid};
    }

    refreshWeather() {
        const now = GLib.get_monotonic_time() / 1000000;
        if (this.weather?.available && this.weather.hasLocation && now - this._lastWeatherUpdate >= 600) {
            this._lastWeatherUpdate = now;
            this.weather.update();
        }
    }

    select(ids) {
        this._selected = new Set(ids);
        if (!this._selected.has('widget:network')) this.pauseNetwork();
        for (const id of Object.keys(this.timers)) {
            if (!this._selected.has(id)) { this.timers[id].reset(); this._schedule(id); }
        }
        if (this._selected.has('widget:battery') && !this._batteryRequested) {
            this._batteryRequested = true;
            Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, null,
                'org.freedesktop.UPower', '/org/freedesktop/UPower/devices/DisplayDevice',
                'org.freedesktop.UPower.Device', this._cancel, (_source, result) => {
                    if (!this._alive) return;
                    try {
                        this._battery = Gio.DBusProxy.new_for_bus_finish(result);
                        this._batteryId = this._battery.connect('g-properties-changed', this._changed);
                        this._changed();
                    } catch (_) { /* Desktops and systems without UPower remain usable. */ }
                });
        }
    }

    pauseNetwork() {
        this._networkGeneration = (this._networkGeneration ?? 0) + 1;
        this._networkCounters = null;
        this._networkTime = undefined;
        this._rate = null;
    }

    refreshNetwork() {
        if (!this._alive || !this._selected.has('widget:network') || this._networkPending) return;
        const now = GLib.get_monotonic_time() / 1000000;
        const elapsed = now - (this._networkTime ?? now);
        if (this._networkTime !== undefined && elapsed < 1) return;
        this._networkTime = now;
        this._networkPending = true;
        const generation = this._networkGeneration ?? 0;
        Gio.File.new_for_path('/proc/net/dev').load_contents_async(this._cancel, (file, result) => {
            this._networkPending = false;
            if (!this._alive || generation !== (this._networkGeneration ?? 0)) return;
            let counters = null;
            try {
                const [ok, bytes] = file.load_contents_finish(result);
                if (ok) counters = networkCounters(new TextDecoder().decode(bytes));
            } catch (_) { /* Unavailable until the next successful read. */ }
            const name = this.settings?.get_string?.('monitor-interface');
            const selected = name && counters?.has(name) ? new Map([[name, counters.get(name)]]) : counters;
            this._rate = counters && (!name || counters.has(name))
                ? networkRate(this._networkCounters, selected, elapsed) : null;
            this._networkCounters = counters;
            this._changed();
        });
    }

    command(id, command, argument) {
        const timer = id === 'widget:stopwatch' ? this.stopwatch : this.timers[id];
        timer[command](argument);
        if (this.timers[id]) this._schedule(id);
        this._changed();
    }

    _schedule(id) {
        if (this._alarms.has(id)) GLib.Source.remove(this._alarms.get(id));
        this._alarms.delete(id);
        const timer = this.timers[id];
        if (!timer.running) return;
        this._alarms.set(id, GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.max(1, Math.ceil(timer.seconds * 1000)), () => {
            this._alarms.delete(id);
            const phase = timer.finish();
            if (phase) Main.notify(id === 'widget:pomodoro' ? 'Pomodoro' : tr('Timer', 'Minutnik'),
                phase === 'done' ? tr('Time is up.', 'Czas minął.') : phase === 'break' ? tr('Time for a break.', 'Czas na przerwę.') : tr('Time to focus.', 'Czas na pracę.'));
            this._changed(); this._schedule(id);
            return GLib.SOURCE_REMOVE;
        }));
    }

    controls(id) {
        const timer = id === 'widget:stopwatch' ? this.stopwatch : this.timers[id];
        const paused = timer === this.stopwatch ? timer.seconds > 0 : timer.seconds > 0 && timer.seconds < timer.duration;
        const primary = timer.running
            ? ['toggle', tr('Pause', 'Pauza'), 'media-playback-pause-symbolic']
            : ['toggle', paused ? tr('Resume', 'Wznów') : tr('Start', 'Start'), 'media-playback-start-symbolic'];
        const secondary = timer === this.stopwatch
            ? ['lap', tr('Record lap', 'Zapisz okrążenie'), 'bookmark-new-symbolic', timer.running]
            : timer.pomodoro
                ? ['skip', timer.phase === 'work' ? tr('Skip to break', 'Przejdź do przerwy') : tr('Skip to focus', 'Przejdź do pracy'), 'media-skip-forward-symbolic']
                : ['reset', tr('Reset timer', 'Wyzeruj minutnik'), 'view-refresh-symbolic'];
        return [primary, secondary];
    }

    populateMenu(menu, id) {
        const widget = this.read(id);
        const info = (text = '') => {
            const item = new PopupMenu.PopupMenuItem(text, {reactive: false, can_focus: false});
            menu.addMenuItem(item);
            return item.label;
        };
        const choose = (title, items, selected, set) => {
            const group = new PopupMenu.PopupSubMenuMenuItem(title);
            menu.addMenuItem(group);
            for (const [value, label] of items) {
                const item = group.menu.addAction(label, () => set(value));
                if (selected === value) item.setOrnament(PopupMenu.Ornament.CHECK);
            }
        };
        const timer = this.timers[id];
        if (timer || id === 'widget:stopwatch') {
            const phase = timer?.pomodoro ? info() : null;
            const actions = this.controls(id).map(([command, label, icon]) =>
                menu.addAction(label, () => this.command(id, command), icon));
            const refresh = current => {
                if (phase) phase.text = `${current.detail}  ·  ${tr('Completed', 'Ukończono')} ${timer.rounds}`;
                this.controls(id).forEach(([, label, icon, enabled = true], i) => {
                    actions[i].label.text = label;
                    actions[i].setIcon(icon);
                    actions[i].setSensitive(enabled);
                });
            };
            if (!timer) {
                menu.addAction(tr('Reset stopwatch', 'Wyzeruj stoper'), () => this.command(id, 'reset'), 'view-refresh-symbolic');
                for (const {number, split} of this.stopwatch.laps)
                    info(`${tr('Lap', 'Okrążenie')} ${number}  ·  ${split}`);
                return refresh;
            }
            if (timer.pomodoro) {
                menu.addAction(tr('Restart this phase', 'Od początku etapu'), () => this.command(id, 'restartPhase'));
                menu.addAction(tr('Reset session', 'Wyzeruj sesję'), () => this.command(id, 'reset'));
            } else {
                for (const minutes of [1, 5])
                    menu.addAction(`+ ${minutes} min`, () => this.command(id, 'extend', minutes));
            }
            const lengths = timer.pomodoro ? [15, 20, 25, 30, 45, 50] : [1, 3, 5, 10, 15, 25, 30, 45, 60];
            choose(timer.pomodoro ? tr('Focus duration', 'Czas pracy') : tr('Duration', 'Czas'),
                lengths.map(n => [n, `${n} min`]), timer.minutes, n => this.command(id, 'reset', n));
            return refresh;
        } else if (id === 'widget:clock') {
            const current = this.settings.get_string('monitor-timezone');
            if (widget.date) info(widget.date);
            const zones = new Set([current, 'UTC', 'Europe/Warsaw', 'Europe/London', 'America/New_York', 'Asia/Tokyo']);
            choose(tr('Time zone', 'Strefa czasowa'), Array.from(zones, zone => [zone, zone]), current,
                zone => this.settings.set_string('monitor-timezone', zone));
            for (const [title, key] of [[tr('Show seconds', 'Pokaż sekundy'), 'monitor-clock-seconds'],
                [tr('12-hour time', 'Format 12-godzinny'), 'monitor-clock-12h']]) {
                const item = new PopupMenu.PopupSwitchMenuItem(title, this.settings.get_boolean(key));
                item.connect('toggled', (_item, state) => this.settings.set_boolean(key, state));
                menu.addMenuItem(item);
            }
            addAppAction(menu, tr('Open Clocks', 'Otwórz Zegary'), 'org.gnome.clocks.desktop');
        } else if (id === 'widget:network') {
            const selected = this.settings.get_string('monitor-interface');
            const down = info();
            const up = info();
            const names = new Set(this._networkCounters?.keys());
            if (selected) names.add(selected);
            choose(tr('Interface', 'Interfejs'), [['', tr('All interfaces', 'Wszystkie interfejsy')],
                ...Array.from(names, name => [name, name])], selected, name => this.settings.set_string('monitor-interface', name));
            addAppAction(menu, tr('Network settings', 'Ustawienia sieci'), 'gnome-network-panel.desktop');
            return current => {
                down.text = current.rx ? `↓  ${tr('Download', 'Pobieranie')}   ${current.rx} ${current.detail}`
                    : tr('Waiting for network data', 'Oczekiwanie na dane sieci');
                up.text = current.tx ? `↑  ${tr('Upload', 'Wysyłanie')}   ${current.tx} ${current.detail}` : '';
                up.get_parent().visible = Boolean(current.tx);
            };
        } else if (id === 'widget:battery') {
            const status = info();
            addAppAction(menu, tr('Power settings', 'Ustawienia zasilania'), 'gnome-power-panel.desktop');
            return current => {
                const charging = tr('Charging', 'Ładowanie');
                status.text = current.charging && current.detail !== charging
                    ? `${charging} · ${current.detail}` : current.detail;
            };
        } else if (id === 'widget:weather') {
            info(widget.detail);
            if (widget.hasTemperature) {
                const sky = this.weather.info.get_sky?.();
                const feels = this.weather.info.get_apparent?.();
                if (sky) info(sky);
                if (feels) info(`${tr('Feels like', 'Odczuwalna')}  ${feels}`);
            }
            if (this.weather?.available)
                menu.addAction(tr('Open Weather', 'Otwórz Pogodę'), () => this.weather.activateApp());
        }
    }

    destroy() {
        this._alive = false;
        this._cancel.cancel();
        for (const alarm of this._alarms.values()) GLib.Source.remove(alarm);
        if (this._batteryId) this._battery.disconnect(this._batteryId);
        if (this._weatherId) this.weather.disconnect(this._weatherId);
    }
}
