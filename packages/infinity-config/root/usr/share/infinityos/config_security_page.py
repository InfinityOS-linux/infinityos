"""Security tab for InfinityConfig: ClamAV & YARA database updates, manual scans, and quarantine."""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import threading

from gi.repository import Gio, GLib, Gtk
import config_security as sec
from config_security_i18n import tr

ENGINE_MODES = ('both', 'clamav', 'yara')


def _text(value: str, css_class: str | None = None, selectable: bool = False) -> Gtk.Label:
    widget = Gtk.Label(label=value, xalign=0, wrap=True, selectable=selectable)
    if css_class:
        widget.add_css_class(css_class)
    return widget


def _prefs_file_path() -> Path:
    base = Path(os.environ.get('XDG_STATE_HOME') or (Path.home() / '.local/state'))
    return base / 'infinityos' / 'security-prefs.json'


class SecurityPage:
    def __init__(self, app, nav, group):
        self.app = app
        self.alive = True
        self.started = False
        self.updating_clamav = False
        self.updating_yara = False
        self.local_runner: sec.ScanRunner | None = None
        self.focused_engine: str | None = None
        self._pending_quick_scan = False
        self._gsettings = self._load_gsettings()

        self.tab = Gtk.ToggleButton(hexpand=True)
        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        tab_box.set_halign(Gtk.Align.CENTER)
        tab_box.append(Gtk.Image.new_from_icon_name('security-high-symbolic'))
        tab_box.append(Gtk.Label(label=tr('Security')))
        self.tab.set_child(tab_box)
        self.tab.add_css_class('infinity-tab')
        self.tab.set_group(group)
        self.tab.connect('toggled', app._select_tab, 'Security')
        nav.append(self.tab)

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ('start', 'end', 'top', 'bottom'):
            getattr(self.body, f'set_margin_{side}')(24)
        self.scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=280)
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_child(self.body)
        app.stack.add_named(self.scroll, 'Security')

        self._build_ui()
        self._watch_state_file()
        self.scroll.connect('map', self._review_if_visible)
        app.window.connect('notify::suspended', self._review_if_visible)
        app.stack.connect('notify::visible-child-name', self.selected)

    @property
    def busy(self) -> bool:
        return bool(self.updating_clamav or self.updating_yara or self.local_runner is not None)

    def _load_gsettings(self):
        try:
            source = Gio.SettingsSchemaSource.get_default()
            if source is not None and source.lookup(sec.SECURITY_SCHEMA, True) is not None:
                return Gio.Settings.new(sec.SECURITY_SCHEMA)
        except Exception:
            pass
        return None

    def _read_pref(self, key: str, default: bool = True) -> bool:
        if self._gsettings is not None:
            try:
                return bool(self._gsettings.get_boolean(key))
            except Exception:
                pass
        prefs = sec.read_json(_prefs_file_path(), {})
        field = 'lockscreen_scan' if key == 'lockscreen-scan-enabled' else 'auto_update'
        val = prefs.get(field)
        return default if val is None else bool(val)

    def _write_pref(self, key: str, value: bool) -> None:
        if self._gsettings is not None:
            try:
                self._gsettings.set_boolean(key, value)
            except Exception:
                pass
        path = _prefs_file_path()
        prefs = sec.read_json(path, {})
        field = 'lockscreen_scan' if key == 'lockscreen-scan-enabled' else 'auto_update'
        prefs[field] = bool(value)
        try:
            sec.atomic_write_json(path, prefs, mode=0o644)
        except OSError:
            pass

    def _build_ui(self) -> None:
        banner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        banner.add_css_class('crystal-banner')
        banner.add_css_class('security')
        self.status_badge = _text(tr('No completed scan'), 'crystal-heading')
        self.status_badge.set_vexpand(True)
        self.status_badge.set_valign(Gtk.Align.END)
        banner.append(self.status_badge)
        self.last_scan_label = _text(tr('Antivirus, rootkit scanning and signature updates'))
        self.last_scan_label.set_vexpand(True)
        self.last_scan_label.set_valign(Gtk.Align.START)
        banner.append(self.last_scan_label)
        self.body.append(banner)

        self.overview_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.overview_card.add_css_class('infinity-row')
        self.overview_card.append(_text(tr('Automatic protection'), 'infinity-setting-name'))
        self.lock_scan_toggle = Gtk.CheckButton(
            label=tr('Scan automatically while the screen is locked')
        )
        self.lock_scan_toggle.get_last_child().set_wrap(True)
        self.lock_scan_toggle.set_active(self._read_pref('lockscreen-scan-enabled', True))
        self.lock_scan_toggle.connect(
            'toggled', lambda btn: self._write_pref('lockscreen-scan-enabled', btn.get_active())
        )
        self.overview_card.append(self.lock_scan_toggle)
        self.overview_card.append(_text(
            tr('Runs on external power. Unlocking or unplugging pauses the scan. '
               'Completed scans are at least 24 hours apart.'), 'infinity-muted'))
        self.schedule_label = _text('', 'infinity-muted')
        self.overview_card.append(self.schedule_label)

        self.auto_update_toggle = Gtk.CheckButton(
            label=tr('Automatically update ClamAV and YARA databases in background')
        )
        self.auto_update_toggle.get_last_child().set_wrap(True)
        self.auto_update_toggle.set_active(self._read_pref('auto-update-enabled', True))
        self.auto_update_toggle.connect(
            'toggled', lambda btn: self._write_pref('auto-update-enabled', btn.get_active())
        )
        self.overview_card.append(self.auto_update_toggle)
        self.body.append(self.overview_card)

        self.clamav_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.clamav_card.add_css_class('infinity-row')
        clam_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        clam_title = _text(tr('ClamAV Antivirus'), 'infinity-setting-name')
        clam_title.set_hexpand(True)
        clam_header.append(clam_title)
        self.clamav_version_badge = _text('—', 'infinity-value', selectable=True)
        clam_header.append(self.clamav_version_badge)
        self.clamav_card.append(clam_header)
        self.clamav_details = _text('', 'infinity-muted', selectable=True)
        self.clamav_card.append(self.clamav_details)
        clam_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.update_clamav_btn = Gtk.Button(label=tr('Update'))
        self.update_clamav_btn.connect('clicked', lambda _b: self.update_database('clamav'))
        clam_actions.append(self.update_clamav_btn)
        self.clamav_card.append(clam_actions)
        self.body.append(self.clamav_card)

        self.yara_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.yara_card.add_css_class('infinity-row')
        yara_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        yara_title = _text(tr('YARA Malware & Rootkit Rules'), 'infinity-setting-name')
        yara_title.set_hexpand(True)
        yara_header.append(yara_title)
        self.yara_version_badge = _text('—', 'infinity-value', selectable=True)
        yara_header.append(self.yara_version_badge)
        self.yara_card.append(yara_header)
        self.yara_details = _text('', 'infinity-muted', selectable=True)
        self.yara_card.append(self.yara_details)
        yara_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.update_yara_btn = Gtk.Button(label=tr('Update'))
        self.update_yara_btn.connect('clicked', lambda _b: self.update_database('yara'))
        yara_actions.append(self.update_yara_btn)
        self.yara_card.append(yara_actions)
        self.body.append(self.yara_card)

        self.scan_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.scan_card.add_css_class('infinity-row')
        self.scan_card.append(_text(tr('On-demand scan'), 'infinity-setting-name'))
        self.scan_card.append(_text(tr('Run a manual scan at any time without locking your PC.'), 'infinity-muted'))

        engine_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        engine_row.append(_text(tr('Scanner engines:'), 'infinity-muted'))
        self.engine_dropdown = Gtk.DropDown.new_from_strings([
            tr('ClamAV + YARA (Recommended)'),
            tr('ClamAV only'),
            tr('YARA only'),
        ])
        self.engine_dropdown.set_hexpand(True)
        engine_row.append(self.engine_dropdown)
        self.scan_card.append(engine_row)

        btn_row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=1,
                              max_children_per_line=4, column_spacing=4, row_spacing=4)
        self.scan_full_btn = Gtk.Button(label=tr('Scan'))
        self.scan_full_btn.connect('clicked', lambda _b: self.start_scan('full'))
        self.scan_quick_btn = Gtk.Button(label=tr('Quick Scan'))
        self.scan_quick_btn.add_css_class('suggested-action')
        self.scan_quick_btn.connect('clicked', lambda _b: self.start_scan('quick'))
        self.scan_dir_btn = Gtk.Button(label=tr('Scan Custom Directory…'))
        self.scan_dir_btn.connect('clicked', self._choose_custom_directory)
        self.scan_file_btn = Gtk.Button(label=tr('Scan File…'))
        self.scan_file_btn.connect('clicked', self._choose_custom_file)
        for btn in (self.scan_quick_btn, self.scan_full_btn, self.scan_dir_btn, self.scan_file_btn):
            btn_row.append(btn)
        self.scan_card.append(btn_row)

        self.progress = Gtk.ProgressBar(show_text=True, visible=False)
        self.scan_card.append(self.progress)

        self.active_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, visible=False)
        self.pause_btn = Gtk.Button(label=tr('Pause'))
        self.pause_btn.connect('clicked', lambda _b: self.toggle_pause_scan())
        self.cancel_btn = Gtk.Button(label=tr('Cancel'))
        self.cancel_btn.connect('clicked', lambda _b: self.cancel_scan())
        self.active_controls.append(self.pause_btn)
        self.active_controls.append(self.cancel_btn)
        self.scan_card.append(self.active_controls)
        self.body.insert_child_after(self.scan_card, banner)

        self.threats_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.threats_card.add_css_class('infinity-row')
        threats_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        threats_title = _text(tr('Detected threats & quarantine'), 'infinity-setting-name')
        threats_title.set_hexpand(True)
        threats_header.append(threats_title)
        self.refresh_btn = Gtk.Button(label=tr('Refresh'))
        self.refresh_btn.connect('clicked', lambda _b: self.refresh())
        threats_header.append(self.refresh_btn)
        self.threats_card.append(threats_header)
        self.threats_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.threats_card.append(self.threats_box)
        self.body.append(self.threats_card)

    def _watch_state_file(self) -> None:
        self._monitor = None
        try:
            cache_dir = sec.user_cache_dir()
            cache_dir.mkdir(parents=True, exist_ok=True)
            gfile = Gio.File.new_for_path(str(cache_dir))
            self._monitor = gfile.monitor_directory(Gio.FileMonitorFlags.NONE, None)
            self._monitor.connect('changed', lambda *_a: GLib.idle_add(self._sync_state_from_disk))
        except Exception:
            self._monitor = None

    def selected(self, *_args) -> None:
        if self.app.stack.get_visible_child_name() == 'Security':
            if not self.started:
                self.started = True
                self.refresh()
            if self._pending_quick_scan:
                self._pending_quick_scan = False
                self.start_scan('quick')

    def focus_engine(self, engine: str | None, quick_scan: bool = False) -> None:
        self.tab.set_active(True)
        self._review_if_visible()
        self.focused_engine = engine
        if engine == 'clamav':
            self.engine_dropdown.set_selected(1)
        elif engine == 'yara':
            self.engine_dropdown.set_selected(2)
        else:
            self.engine_dropdown.set_selected(0)
        if not self.started:
            self.started = True
            self.refresh()
        if quick_scan:
            self.start_scan('quick')

    def close(self, *_args) -> bool:
        if self.busy:
            self.app.status.set_text(
                tr('Wait for the current security update or scan to finish, or cancel the scan first.')
            )
            return True
        self.alive = False
        if self._monitor is not None:
            self._monitor.cancel()
            self._monitor = None
        return False

    def refresh(self) -> None:
        if not self.alive:
            return
        self._sync_state_from_disk()
        self._render_threats()

        def worker():
            clam_info = sec.clamav_database_info()
            yara_info = sec.yara_database_info()
            GLib.idle_add(self._apply_db_info, clam_info, yara_info)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_db_info(self, clam_info: dict, yara_info: dict) -> bool:
        if not self.alive:
            return False

        # ClamAV UI
        if not clam_info.get('installed'):
            self.clamav_version_badge.set_text(tr('Engine not installed'))
            self.clamav_details.set_text('')
        else:
            ver = clam_info.get('display_version') or tr('Database not initialized yet')
            self.clamav_version_badge.set_text(ver)
            lines = []
            if clam_info.get('engine_version'):
                lines.append(tr('Engine: {version}').format(version=clam_info['engine_version']))
            if isinstance(clam_info.get('signatures'), int):
                lines.append(tr('Signatures: {count}').format(count=f"{clam_info['signatures']:,}"))
            if clam_info.get('updated_at'):
                lines.append(tr('Updated: {time}').format(time=clam_info['updated_at']))
            self.clamav_details.set_text(' • '.join(lines))

        # YARA UI
        if not yara_info.get('installed'):
            self.yara_version_badge.set_text(tr('Engine not installed'))
            self.yara_details.set_text('')
        else:
            yver = f"v{yara_info['version']}" if yara_info.get('version') else tr('Database not initialized yet')
            self.yara_version_badge.set_text(yver)
            ylines = []
            if yara_info.get('engine_version'):
                ylines.append(tr('Engine: {version}').format(version=yara_info['engine_version']))
            if isinstance(yara_info.get('rule_count'), int):
                ylines.append(tr('Rules loaded: {count}').format(count=f"{yara_info['rule_count']:,}"))
            if yara_info.get('updated_at'):
                ylines.append(tr('Updated: {time}').format(time=yara_info['updated_at']))
            self.yara_details.set_text(' • '.join(ylines))

        return False

    def update_database(self, engine: str) -> None:
        is_clam = engine == 'clamav'
        if (is_clam and self.updating_clamav) or (not is_clam and self.updating_yara):
            return
        btn = self.update_clamav_btn if is_clam else self.update_yara_btn
        if is_clam:
            self.updating_clamav = True
        else:
            self.updating_yara = True
        btn.set_sensitive(False)
        btn.set_label(tr('Updating…'))
        self.app.status.set_text(tr('Updating…'))

        def worker():
            ok, detail = sec.update_database_privileged(engine)
            clam_info = sec.clamav_database_info()
            yara_info = sec.yara_database_info()
            GLib.idle_add(self._finish_update, engine, ok, detail, clam_info, yara_info)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_update(self, engine: str, ok: bool, _detail: str, clam_info: dict, yara_info: dict) -> bool:
        is_clam = engine == 'clamav'
        if is_clam:
            self.updating_clamav = False
        else:
            self.updating_yara = False
        if not self.alive:
            return False
        btn = self.update_clamav_btn if is_clam else self.update_yara_btn
        btn.set_sensitive(True)
        btn.set_label(tr('Update'))
        self._apply_db_info(clam_info, yara_info)
        if ok:
            self.app.status.set_text(tr('ClamAV database updated.' if is_clam else 'YARA rules updated.'))
        else:
            self.app.status.set_text(tr('Database update failed or authentication was cancelled.'))
        return False

    def selected_engine_mode(self) -> str:
        idx = self.engine_dropdown.get_selected()
        if 0 <= idx < len(ENGINE_MODES):
            return ENGINE_MODES[idx]
        return 'both'

    def _choose_custom_directory(self, _button) -> None:
        if not hasattr(Gtk, 'FileDialog'):
            return
        dialog = Gtk.FileDialog(title=tr('Select directory to scan'))
        dialog.select_folder(self.app.window, None, self._on_folder_chosen)

    def _on_folder_chosen(self, dialog, result) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return
        if folder and folder.get_path():
            self.start_scan('custom', custom_target=Path(folder.get_path()))

    def _choose_custom_file(self, _button) -> None:
        if not hasattr(Gtk, 'FileDialog'):
            return
        dialog = Gtk.FileDialog(title=tr('Select file to scan'))
        dialog.open(self.app.window, None, self._on_file_chosen)

    def _on_file_chosen(self, dialog, result) -> None:
        try:
            chosen = dialog.open_finish(result)
        except GLib.Error:
            return
        if chosen and chosen.get_path():
            self.start_scan('custom', custom_target=Path(chosen.get_path()))

    def start_scan(self, scope: str, custom_target: Path | None = None) -> None:
        engines = self.selected_engine_mode()
        # Prefer delegating to the session security monitor if listening; fallback to in-process runner
        resp = sec.send_monitor_command({
            'command': 'scan',
            'scope': scope,
            'engines': engines,
            'target': str(custom_target) if custom_target else None,
        })
        if resp is not None or sec.control_socket_path().exists():
            # A busy monitor or lost response must never spawn a second worker.
            if not resp or not resp.get('ok'):
                self.app.status.set_text(tr('Scanner busy or unavailable.'))
            self._sync_state_from_disk()
            return
        if self.local_runner is not None:
            return
        self._run_inprocess_scan(scope, engines, custom_target)

    def _place_controls(self, automatic: bool) -> None:
        card = self.overview_card if automatic else self.scan_card
        if self.progress.get_parent() == card:
            return
        for widget in (self.progress, self.active_controls):
            widget.get_parent().remove(widget)
            card.append(widget)
        if automatic:
            card.reorder_child_after(self.progress, self.schedule_label)
            card.reorder_child_after(self.active_controls, self.progress)

    def _run_inprocess_scan(self, scope: str, engines: str, custom_target: Path | None) -> None:
        self._set_scan_buttons_sensitive(False)
        self._place_controls(False)
        self.progress.set_visible(True)
        self.progress.set_fraction(0.0)
        self.progress.set_text(tr('Preparing scan targets…'))
        self.active_controls.set_visible(True)
        self.pause_btn.set_visible(True)
        self.pause_btn.set_label(tr('Pause'))
        self.status_badge.set_text(tr('Scanning ({percent}%)').format(percent='00'))

        def worker():
            clam_info = sec.clamav_database_info()
            if engines in ('both', 'clamav') and clam_info.get('installed') and not clam_info.get('ready'):
                GLib.idle_add(self.progress.set_text, tr('Initializing ClamAV database…'))
                clam_info = sec.ensure_clamav_initialized(interactive=True)
            yara_info = sec.yara_database_info()
            GLib.idle_add(self._apply_db_info, clam_info, yara_info)
            targets = sec.collect_scan_targets(
                scope=scope,
                custom_target=custom_target,
                need_clamav=engines in ('both', 'clamav'),
                need_yara=engines in ('both', 'yara'),
            )

            def on_progress(stage, scanned, total, _threats_len, paused):
                GLib.idle_add(self._update_local_progress, stage, scanned, total, paused)

            runner = sec.ScanRunner(
                targets=targets,
                engines=engines,
                lockscreen=False,
                clamav_info=clam_info,
                yara_info=yara_info,
                on_progress=on_progress,
            )
            self.local_runner = runner
            result = runner.run()
            self.local_runner = None
            GLib.idle_add(self._finish_local_scan, result)

        threading.Thread(target=worker, daemon=True).start()

    def _update_local_progress(self, stage: str | None, scanned: int, total: int, paused: bool) -> bool:
        if not self.alive:
            return False
        frac = (scanned / total) if total > 0 else 0.0
        pct = f'{min(100, max(0, int((scanned * 100) // total))) if total > 0 else 0:02d}'
        self.progress.set_fraction(min(1.0, max(0.0, frac)))
        label_stage = stage or 'ClamAV / YARA'
        if paused:
            self.progress.set_text(tr('Paused'))
            self.pause_btn.set_label(tr('Resume'))
            self.status_badge.set_text(tr('Paused'))
        else:
            self.progress.set_text(
                tr('{engine} · {scanned} / {total} checks').format(
                    engine=label_stage, scanned=scanned, total=total
                )
            )
            self.pause_btn.set_label(tr('Pause'))
            self.status_badge.set_text(tr('Scanning ({percent}%)').format(percent=pct))
        return False

    def _finish_local_scan(self, result: dict) -> bool:
        if not self.alive:
            return False
        self._set_scan_buttons_sensitive(True)
        self.progress.set_visible(False)
        self.active_controls.set_visible(False)
        sec.sync_threats_count_in_state()
        self._sync_state_from_disk()
        self._render_threats()
        if result.get('cancelled'):
            self.app.status.set_text(tr('Scan cancelled.'))
        elif not result.get('complete'):
            self.app.status.set_text(tr('Scan incomplete'))
        elif result.get('threats'):
            self.app.status.set_text(
                tr('Scan completed. Threats found: {count}.').format(count=len(result['threats']))
            )
        else:
            self.app.status.set_text(
                tr('Scan completed. No threats found ({files} files checked).').format(
                    files=result.get('scanned_files', 0)
                )
            )
        return False

    def toggle_pause_scan(self) -> None:
        if self.local_runner is not None:
            if self.local_runner.paused:
                self.local_runner.resume()
            else:
                self.local_runner.pause()
            return
        state = sec.read_json(sec.state_file_path(), sec.default_state())
        sec.send_monitor_command({'command': 'resume' if state.get('paused') else 'pause'})
        self._sync_state_from_disk()

    def cancel_scan(self) -> None:
        if self.local_runner is not None:
            self.local_runner.cancel()
            return
        sec.send_monitor_command({'command': 'cancel'})
        self._sync_state_from_disk()

    def _set_scan_buttons_sensitive(self, sensitive: bool) -> None:
        for widget in (self.scan_full_btn, self.scan_quick_btn, self.scan_dir_btn,
                       self.scan_file_btn, self.engine_dropdown):
            widget.set_sensitive(sensitive)

    def _sync_state_from_disk(self) -> bool:
        if not self.alive or self.local_runner is not None:
            return False
        state = sec.read_json(sec.state_file_path(), sec.default_state())
        scanning = bool(state.get('lockscreen_scanning') or state.get('manual_scanning'))
        paused = bool(state.get('paused'))
        threats_count = int(state.get('threats_count') or 0)

        scanned = int(state.get('scanned_files') or 0)
        total = int(state.get('total_files') or 0)
        raw_pct = state.get('percent')
        pct_num = int(raw_pct) if isinstance(raw_pct, (int, float)) else (int((scanned * 100) // total) if total > 0 else 0)
        pct_str = f'{min(100, max(0, pct_num)):02d}'

        reason = state.get('automatic_state')
        manual_active = bool(state.get('manual_scanning'))
        paused_text = tr('Paused')
        if not manual_active:
            if reason == 'power':
                paused_text = tr('Waiting for external power')
            elif reason == 'retry':
                paused_text = tr('Scan incomplete')
            elif reason == 'disabled':
                paused_text = tr('Automatic scans off')
            elif reason == 'unlocked':
                paused_text = tr('Paused (screen unlocked)')

        if threats_count:
            badge = tr('Threats detected: {count}').format(count=threats_count)
        elif scanning and paused:
            badge = paused_text
        elif scanning:
            badge = tr('Scanning ({percent}%)').format(percent=pct_str)
        elif state.get('scan_failed'):
            badge = tr('Scan incomplete')
        elif reason == 'power':
            badge = paused_text
        else:
            badge = tr('No threats detected' if state.get('last_scan_completed') else 'No completed scan')
        self.status_badge.set_text(badge)

        def local_time(timestamp):
            return datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M')

        previous = state.get('last_automatic')
        due = state.get('next_eligible')
        lines = [tr('Last automatic scan · {time}').format(time=local_time(previous) if previous else tr('Never'))]
        if reason == 'disabled':
            lines.append(tr('Automatic scans off'))
        elif due and reason in ('cooldown', 'retry'):
            lines.append(tr('Next eligible · {time}').format(time=local_time(due)))
        elif reason == 'power':
            lines.append(tr('Waiting for external power'))
        elif reason == 'running':
            lines.append(tr('Scanning…'))
        else:
            lines.append(tr('Resumes on the next eligible lock') if state.get('automatic_pending')
                         else tr('Due on the next eligible lock'))
        self.schedule_label.set_text('\n'.join(lines))
        self.schedule_label.set_visible(bool(reason))

        last_done = state.get('last_scan_completed')
        if last_done:
            self.last_scan_label.set_text(tr('Last completed scan: {time}').format(time=last_done))
        else:
            self.last_scan_label.set_text(
                tr('Antivirus, rootkit scanning and signature updates')
            )

        self._place_controls(scanning and not manual_active)
        self.pause_btn.set_visible(manual_active)
        self._set_scan_buttons_sensitive(not manual_active)
        self.progress.set_visible(scanning)
        self.active_controls.set_visible(scanning)
        if scanning:
            self.progress.set_fraction(min(1.0, (scanned / total) if total > 0 else (pct_num / 100.0)))
            stage = state.get('engine_stage') or 'ClamAV / YARA'
            if paused:
                self.progress.set_text(f'{paused_text} · {pct_num}%')
            elif stage == 'initializing':
                self.progress.set_text(tr('Initializing ClamAV database…'))
            elif stage == 'preparing':
                self.progress.set_text(tr('Preparing scan targets…'))
            else:
                self.progress.set_text(
                    tr('{engine} · {scanned} / {total} checks').format(
                        engine=stage, scanned=scanned, total=total
                    )
                )
            self.pause_btn.set_label(tr('Resume' if paused else 'Pause'))
        return False

    def _can_review(self) -> bool:
        return (self.alive and self.scroll.get_mapped() and not self.app.window.is_suspended()
                and self.app.stack.get_visible_child_name() == 'Security')

    def _review_if_visible(self, *_args):
        if self._can_review():
            self._render_threats()

    def _render_threats(self) -> None:
        while self.threats_box.get_first_child():
            self.threats_box.remove(self.threats_box.get_first_child())
        items = sec.load_threats()
        if not items:
            self.threats_box.append(_text(tr('No active threats or quarantined files.'), 'infinity-muted'))
            return
        for item in items:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            quarantined = item.get('state') == 'quarantined'
            badge = tr('Quarantined') if quarantined else tr('Active threat')
            heading = _text(f"[{item.get('engine', 'Security')}] {item.get('signature', '')} — {badge}",
                            'infinity-setting-name', selectable=True)
            row.append(heading)
            name = os.fsencode(item.get('path', '')).decode('utf-8', 'replace')
            row.append(_text(name, 'infinity-muted', selectable=True))
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tid = item['id']
            if not quarantined:
                qbtn = Gtk.Button(label=tr('Quarantine'))
                qbtn.connect('clicked', lambda _b, threat_id=tid: self._action_quarantine(threat_id))
                actions.append(qbtn)
            rbtn = Gtk.Button(label=tr('Restore & Allow'))
            rbtn.connect('clicked', lambda _b, threat_id=tid: self._action_restore(threat_id))
            actions.append(rbtn)
            dbtn = Gtk.Button(label=tr('Delete'))
            dbtn.connect('clicked', lambda _b, rec=item: self._confirm_delete(rec))
            actions.append(dbtn)
            row.append(actions)
            self.threats_box.append(row)
        if self._can_review():
            try:
                sec.acknowledge_displayed_threats(items)
            except OSError as error:
                self.app.status.set_text(str(error))

    def _action_quarantine(self, threat_id: str) -> None:
        try:
            sec.quarantine_threat(threat_id)
            self.app.status.set_text(tr('File moved to quarantine.'))
        except OSError as exc:
            self.app.status.set_text(tr('Could not complete file action: {error}').format(error=exc))
        self._sync_state_from_disk()
        self._render_threats()

    def _action_restore(self, threat_id: str) -> None:
        try:
            sec.restore_threat(threat_id, allow=True)
            self.app.status.set_text(tr('File restored and added to allowlist.'))
        except OSError as exc:
            self.app.status.set_text(tr('Could not complete file action: {error}').format(error=exc))
        self._sync_state_from_disk()
        self._render_threats()

    def _confirm_delete(self, record: dict) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self.app.window,
            modal=True,
            text=tr('Delete permanently?'),
            secondary_text=tr('This permanently removes {path}. This action cannot be undone.').format(
                path=record.get('path', '')
            ),
        )
        dialog.add_button(tr('Cancel'), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr('Delete'), Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def on_response(dlg, answer):
            dlg.destroy()
            if answer == Gtk.ResponseType.OK:
                try:
                    sec.delete_threat(record['id'])
                    self.app.status.set_text(tr('Threat entry deleted.'))
                except OSError as exc:
                    self.app.status.set_text(tr('Could not complete file action: {error}').format(error=exc))
                self._sync_state_from_disk()
                self._render_threats()

        dialog.connect('response', on_response)
        dialog.present()
