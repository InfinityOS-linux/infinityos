"""InfinityConfig GPU monitoring and reviewed, time-limited LACT changes."""
from concurrent.futures import ThreadPoolExecutor
import math
from pathlib import Path

from gi.repository import Gio, GLib, Gtk

import config_overclocking as lact
from config_overclocking_i18n import tr
from config_design_widgets import banner, copy, section


V = Gtk.Orientation.VERTICAL


def button(title, callback, primary=False):
    item = Gtk.Button(label=tr(title), valign=Gtk.Align.CENTER)
    if primary:
        item.add_css_class('config-primary')
    item.connect('clicked', lambda _: callback())
    return item


def clear(box):
    while child := box.get_first_child():
        box.remove(child)


def chart(lines, height=28, selected=None):
    area = Gtk.DrawingArea(content_height=height, hexpand=True)

    def draw(widget, cr, width, h):
        values = [y for line in lines for x, y in line if y is not None]
        xs = [x for line in lines for x, y in line]
        if len(values) < 2 or not xs:
            return
        left, bottom = min(xs), min(values)
        span = max(1, max(xs) - left)
        vertical = max(1, max(values) - bottom)

        def position(x, y):
            return (6 + max(0, width - 12) * (x - left) / span,
                    h - 6 - (h - 12) * (y - bottom) / vertical)

        color = widget.get_color()
        for i, line in enumerate(lines):
            cr.set_source_rgba(color.red, color.green, color.blue, .35 if i + 1 < len(lines) else 1)
            cr.set_line_width(2)
            for x, y in line:
                if y is None:
                    cr.new_sub_path()
                else:
                    cr.line_to(*position(x, y))
            cr.stroke()
        if selected:
            x, y = position(*selected())
            cr.set_source_rgba(color.red, color.green, color.blue, .45)
            cr.set_line_width(1)
            cr.move_to(x, 0)
            cr.line_to(x, h)
            cr.stroke()
            cr.set_source_rgb(color.red, color.green, color.blue)
            cr.arc(x, y, 5, 0, math.tau)
            cr.fill()
    area.add_css_class('oc-chart')
    area.set_draw_func(draw)
    return area


class OverclockingPage:
    def __init__(self, app, nav, group, compact=False, client=lact.Client):
        self.app, self.compact, self.client = app, compact, client
        self.alive, self.busy, self.generation = True, False, 0
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='lact')
        self.timer = self.poll = 0
        self.device = self.trial = None
        self.tab = Gtk.ToggleButton(hexpand=True)
        title = Gtk.Box(spacing=12)
        title.append(Gtk.Image.new_from_icon_name('power-profile-performance-symbolic'))
        title.append(Gtk.Label(label=tr('Overclocking')))
        self.tab.set_child(title)
        self.tab.add_css_class('infinity-tab')
        self.tab.set_group(group)
        self.tab.connect('toggled', app._select_tab, 'Overclocking')
        nav.append(self.tab)
        self.page = Gtk.Box(orientation=V, spacing=12, margin_start=20, margin_end=20,
                            margin_top=10, margin_bottom=15)
        self.page.add_css_class('config-tools')
        self.page.add_css_class('oc-page')
        self.scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.body = Gtk.Box(orientation=V, spacing=12, margin_end=5, margin_bottom=12)
        self.scroll.set_child(self.body)
        self.page.append(self.scroll)
        self.footer = Gtk.Box(orientation=V if compact else Gtk.Orientation.HORIZONTAL, spacing=8)
        self.footer.add_css_class('infinity-footer')
        self.notice = copy('')
        self.notice.set_hexpand(True)
        self.actions = Gtk.Box(spacing=7, halign=Gtk.Align.END)
        self.footer.append(self.notice)
        self.footer.append(self.actions)
        self.page.append(self.footer)
        app.stack.add_named(self.page, 'Overclocking')
        app.stack.connect('notify::visible-child-name', self.selected)

    def stop(self):
        self.generation += 1
        for source in (self.poll, self.timer):
            if source:
                GLib.source_remove(source)
        self.poll = self.timer = 0

    def close(self):
        self.alive = False
        self.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def selected(self, *_):
        if not self.alive or self.busy:
            return
        if self.app.stack.get_visible_child_name() == 'Overclocking':
            self.load()
        else:
            self.stop()

    def run(self, work, done):
        generation = self.generation

        def deliver(future):
            if not self.alive or generation != self.generation:
                return
            try:
                done(future.result())
            except Exception as error:
                self.failure(error)

        self.pool.submit(work).add_done_callback(lambda future: GLib.idle_add(deliver, future))

    def error(self, title, detail):
        self.stop()
        self.busy = False
        clear(self.body)
        clear(self.actions)
        self.notice.set_text('')
        self.body.append(banner('overclocking', tr(title), tr(detail)))
        self.tools(self.actions)

    def failure(self, error):
        if isinstance(error, lact.Rejected):
            self.error('LACT declined the request', 'Check the driver and any pending change in LACT.')
        elif self.busy or isinstance(error, lact.Changed):
            self.error('Check GPU settings', 'The profile changed or the result is uncertain. Check LACT before retrying.')
        elif isinstance(error, PermissionError):
            self.error('Access denied', 'Ask your administrator for access to the LACT socket.')
        elif isinstance(error, (FileNotFoundError, ConnectionRefusedError)):
            self.error('LACT is offline', 'Install system updates, then start lactd.service or restart your computer.')
        else:
            self.error('GPU readings unavailable', 'Check the LACT service and graphics driver, then retry.')

    def tools(self, row):
        if Path('/usr/bin/lact').is_file():
            row.append(button('Open LACT', self.launch))
        row.append(button('Refresh', self.load))

    def launch(self):
        try:
            Gio.Subprocess.new(['/usr/bin/lact', 'gui'], Gio.SubprocessFlags.NONE)
        except GLib.Error:
            self.notice.set_text(tr('Could not open LACT.'))

    def load(self, message=''):
        self.stop()
        clear(self.body)
        clear(self.actions)
        self.notice.set_text(tr('Reading GPU settings…'))
        self.edits = {}
        selected = self.device

        def read():
            with self.client() as client:
                devices = client.devices()
                if not devices:
                    return None
                device = selected if selected in devices else next(iter(devices))
                return devices, client.snapshot(device)

        def loaded(data):
            if not data:
                self.error('No compatible GPU found', 'LACT found no supported GPU. Check the graphics driver and refresh.')
                return
            self.devices, self.snapshot = data
            self.device = self.snapshot.device
            self.curve = {k: f for k, f in self.snapshot.fields.items() if f.voltage}
            self.history = [[] for _ in range(4)]
            self.edit()
            self.sample(self.snapshot.stats)
            if message:
                self.notice.set_text(tr(message))
            self.schedule()

        self.run(read, loaded)

    def schedule(self):
        def read():
            self.poll = 0
            device = self.device

            def work():
                with self.client() as client:
                    return client.request('device_stats', id=device)

            def done(stats):
                self.sample(stats)
                self.schedule()

            self.run(work, done)
            return GLib.SOURCE_REMOVE
        self.poll = GLib.timeout_add(1000, read)

    def sample(self, stats):
        sensor, values = lact.readings(stats)
        self.sensor = sensor
        for line, latest in zip(self.history, values):
            line.append((line[-1][0] + 1 if line else 0, latest))
            del line[:-45]
        self.update_metrics()

    def update_metrics(self):
        for i, (name, value, graph, unit) in enumerate(self.metrics):
            if i == 0:
                name.set_text(tr('Temperature') + (f' · {self.sensor}' if self.sensor else ''))
            latest = self.history[i][-1][1]
            value.set_text(tr('Unavailable') if latest is None else f'{latest:.0f} {unit}')
            graph.set_visible(latest is not None)
            graph.queue_draw()

    def header(self, editing):
        name = self.devices[self.device]
        profile = self.snapshot.profile or tr('Default profile')
        hero = banner('overclocking', name, 'LACT  ·  ' + profile)
        self.body.append(hero)
        if editing:
            row = Gtk.Box(orientation=V if self.compact else Gtk.Orientation.HORIZONTAL, spacing=8)
            if len(self.devices) > 1:
                names = [f'{n} · {d[-12:]}' for d, n in self.devices.items()]
                picker = Gtk.DropDown.new_from_strings(names)
                picker.set_size_request(100, -1)
                picker.set_enable_search(True)
                picker.set_hexpand(True)
                picker.set_selected(list(self.devices).index(self.device))
                picker.connect('notify::selected', self.choose)
                picker.update_property([Gtk.AccessibleProperty.LABEL], [tr('Graphics card')])
                row.append(picker)
            elif not self.compact:
                row.append(Gtk.Box(hexpand=True))
            actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
            self.tools(actions)
            row.append(actions)
            self.body.append(row)
        self.metrics = []
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=10, row_spacing=6)
        columns = 2 if self.compact else 4
        for i, (title, unit) in enumerate([('Temperature', '°C'), ('Power draw', 'W'),
                                           ('GPU clock', 'MHz'), ('Fan speed', 'RPM')]):
            cell = Gtk.Box(orientation=V, spacing=2)
            name = copy(tr(title))
            value = copy('', 'infinity-page-title')
            trace = chart([self.history[i]])
            values = Gtk.Box(spacing=7)
            values.append(value)
            values.append(trace)
            cell.append(name)
            cell.append(values)
            grid.attach(cell, i % columns, i // columns, 1, 1)
            self.metrics.append((name, value, trace, unit))
        self.body.append(grid)
        if self.history[0]:
            self.update_metrics()
        self.scroll.get_vadjustment().set_value(0)

    def choose(self, picker, *_):
        self.device = list(self.devices)[picker.get_selected()]
        self.load()

    def edit(self):
        clear(self.body)
        clear(self.actions)
        self.header(True)
        if self.snapshot.reason:
            self.body.append(copy(tr(self.snapshot.reason)))
        if not self.snapshot.fields:
            self.notice.set_text(tr('Monitoring only'))
            return
        self.body.append(section(tr('Manual tuning')))
        self.rows = {}
        self.units = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self.ends = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
        self.body.append(self.form())
        if self.curve:
            self.curve_editor()
        self.discard = button('Discard', self.load)
        self.review_button = button('Review changes', self.review, True)
        self.actions.append(self.discard)
        self.actions.append(self.review_button)
        self.sync()

    def form(self):
        card = Gtk.Box(orientation=V, spacing=8)
        card.add_css_class('infinity-row')
        for key, field in self.snapshot.fields.items():
            if field.voltage:
                continue
            if card.get_first_child():
                card.append(Gtk.Separator())
            card.append(self.control(key))
        card.set_visible(card.get_first_child() is not None)
        return card

    def control(self, key):
        field = self.snapshot.fields[key]
        row = Gtk.Box(orientation=V if self.compact else Gtk.Orientation.HORIZONTAL, spacing=10)
        label = Gtk.Box(orientation=V, width_request=185, valign=Gtk.Align.CENTER)
        title = tr(field.title)
        label.append(copy(title, 'infinity-setting-name'))
        detail = copy('')
        label.append(detail)
        row.append(label)
        controls = Gtk.Box(spacing=8)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, field.low, field.high, 1)
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        for bound in (field.low, field.high):
            scale.add_mark(bound, Gtk.PositionType.BOTTOM, str(bound * field.ratio))
        value = Gtk.SpinButton.new_with_range(field.low * field.ratio, field.high * field.ratio, field.ratio)
        value.set_snap_to_ticks(True)
        value.set_width_chars(5)
        value.set_numeric(True)
        for widget in (scale, value):
            widget.update_property([Gtk.AccessibleProperty.LABEL], [title + ' ' + field.unit])
        controls.append(scale)
        controls.append(value)
        # Reserve the same trailing space even when only some rows have a reset.
        end = Gtk.Box(spacing=8)
        unit = Gtk.Label(label=field.unit, xalign=0)
        self.units.add_widget(unit)
        end.append(unit)
        reset = Gtk.Button(icon_name='edit-undo-symbolic', tooltip_text=tr('Use driver default'),
                           valign=Gtk.Align.CENTER, visible=field.configured)
        end.append(reset)
        self.ends.add_widget(end)
        controls.append(end)
        row.append(controls)
        self.rows[key] = row, detail, reset
        current = self.edits.get(key, field.current)
        if current is None:
            current = field.current
        scale.set_value(current)
        value.set_value(current * field.ratio)

        def change(widget):
            v = round(widget.get_value() / (field.ratio if widget is value else 1))
            self.stage(key, v)
            scale.set_value(v)
            value.set_value(v * field.ratio)
            self.sync()

        def automatic(_):
            scale.set_value(field.current)
            value.set_value(field.current * field.ratio)
            if self.edits.get(key, False) is None:
                self.edits.pop(key)
            else:
                self.edits[key] = None
            self.sync()

        scale.connect('value-changed', change)
        value.connect('value-changed', change)
        reset.connect('clicked', automatic)
        return row

    def stage(self, key, value):
        if value == self.snapshot.fields[key].current:
            self.edits.pop(key, None)
        else:
            self.edits[key] = value

    def curve_editor(self):
        self.body.append(section(tr('Voltage–frequency curve')))
        box = Gtk.Box(orientation=V, spacing=8)
        box.add_css_class('infinity-row')
        self.body.append(box)
        box.append(copy(tr('Choose a voltage and set its clock. Flatten limits higher voltage points to that clock.')))
        self.line = []
        baseline = [(f.voltage, f.current) for f in self.curve.values()]
        self.graph = chart([baseline, self.line], 104,
                           selected=lambda: (self.curve[self.point].voltage, self.target(self.point)))
        box.append(self.graph)
        legend = Gtk.Box(spacing=8)
        for value in (min(v for v, _ in baseline), max(v for v, _ in baseline)):
            endpoint = copy(f'{value} mV')
            endpoint.set_hexpand(True)
            if legend.get_first_child():
                endpoint.set_xalign(1)
            legend.append(endpoint)
        box.append(legend)
        tools = Gtk.Box(spacing=8)
        points = Gtk.DropDown.new_from_strings([f.title for f in self.curve.values()])
        points.set_hexpand(True)
        points.update_property([Gtk.AccessibleProperty.LABEL], [tr('Voltage point')])
        tools.append(points)
        self.flatten = button('Flatten', self.flatten_curve)
        tools.append(self.flatten)
        box.append(tools)
        holder = Gtk.Box(orientation=V)
        box.append(holder)
        self.point = None

        def select(*_):
            self.rows.pop(self.point, None)
            self.point = list(self.curve)[points.get_selected()]
            clear(holder)
            holder.append(self.control(self.point))
            self.sync()

        points.connect('notify::selected', select)
        self.point = list(self.curve)[0]
        holder.append(self.control(self.point))

    def target(self, key):
        field = self.curve[key]
        value = self.edits.get(key, field.current)
        return field.base if value is None else value

    def flatten_curve(self):
        selected = self.curve[self.point]
        limit = self.target(self.point)
        for key, field in self.curve.items():
            if field.voltage > selected.voltage and self.target(key) > limit:
                self.stage(key, limit)
        self.sync()

    def sync(self):
        for key, (row, label, reset) in self.rows.items():
            field = self.snapshot.fields[key]
            automatic = self.edits.get(key, False) is None
            if automatic:
                label.set_text(tr('Driver default'))
            else:
                prefix = tr('Applied') if field.configured else tr('Automatic')
                label.set_text(prefix + ' · ' + field.display(field.current))
            reset.set_tooltip_text(tr('Undo') if automatic else tr('Use driver default'))
            scale = row.get_last_child().get_first_child()
            scale.set_sensitive(not automatic)
            scale.get_next_sibling().set_sensitive(not automatic)
            if key in self.edits:
                label.add_css_class('infinity-value')
            else:
                label.remove_css_class('infinity-value')
        if self.curve:
            locked = 'gpu_clock_offsets' in self.edits
            self.rows[self.point][0].set_sensitive(not locked)
            if 'gpu_clock_offsets' in self.rows:
                self.rows['gpu_clock_offsets'][0].set_sensitive(not self.curve.keys() & self.edits.keys())
            self.line[:] = [(f.voltage, self.target(k)) for k, f in self.curve.items()]
            self.graph.queue_draw()
            limit = self.target(self.point)
            higher = [f for k, f in self.curve.items()
                      if f.voltage > self.curve[self.point].voltage and self.target(k) > limit]
            self.flatten.set_sensitive(not locked and bool(higher) and all(f.low <= limit <= f.high for f in higher))
        self.discard.set_sensitive(bool(self.edits))
        self.review_button.set_sensitive(bool(self.edits))
        self.notice.set_text(tr('Pending changes') + f' · {len(self.edits)}' if self.edits else tr('No pending changes'))

    def review(self):
        self.snapshot.merge(self.edits)
        clear(self.body)
        clear(self.actions)
        self.header(False)
        self.body.append(section(tr('Review changes')))
        self.body.append(copy(tr('Save your work. Unstable settings can freeze the system. A short trial cannot prove stability.')))
        for key, new in self.edits.items():
            field = self.snapshot.fields[key]
            target = field.display(new) if new is not None else tr('Driver default')
            self.body.append(copy(f'{tr(field.title)}   ·   {field.display(field.current)} → {target}',
                                  'infinity-setting-name'))
        self.notice.set_text(tr('LACT reverts unconfirmed changes. Close other tuning tools.'))
        self.actions.append(button('Back', self.edit))
        self.actions.append(button('Try settings', self.start, True))

    def start(self):
        if self.busy:
            return
        self.stop()
        self.busy = True
        clear(self.actions)
        self.notice.set_text(tr('Checking GPU settings…'))
        snapshot, edits = self.snapshot, self.edits.copy()

        def work():
            client = self.client()
            try:
                return client.start(snapshot, edits)
            except Exception:
                client.close()
                raise

        self.run(work, self.countdown)

    def countdown(self, trial):
        self.trial = trial
        self.actions.append(button('Revert now', lambda: self.finish(False)))
        keep = button('Keep settings', lambda: self.finish(True), True)
        self.actions.append(keep)
        # A double click on Try must never double as consent to persist.
        keep.set_sensitive(False)
        armed = trial.client.clock() + .6

        def tick():
            left = trial.deadline - trial.client.clock()
            keep.set_sensitive(trial.client.clock() >= armed)
            if left <= .1:
                self.timer = 0
                self.finish(False)
                return GLib.SOURCE_REMOVE
            self.notice.set_text(tr('Reverting in {n} s').format(n=math.ceil(left)))
            return GLib.SOURCE_CONTINUE
        if tick():
            self.timer = GLib.timeout_add(100, tick)

    def finish(self, keep):
        if not self.trial:
            return
        self.stop()
        trial, self.trial = self.trial, None
        clear(self.actions)
        self.notice.set_text(tr('Checking GPU settings…'))

        def done(_):
            self.busy = False
            self.load('Settings kept.' if keep else 'Previous settings restored.')

        self.run(lambda: trial.finish(keep), done)
