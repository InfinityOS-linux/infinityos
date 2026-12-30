"""Local LACT 0.10.2 protocol. No GTK, sysfs writes or persistent client settings."""
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import socket
import time


SOCKET = '/run/lactd.sock'
VERSION = '0.10.2'
MAX_REPLY = 2 ** 20


class Rejected(Exception):
    """The daemon returned an error for a request."""


class Changed(Exception):
    """A stale draft, lost trial or unverifiable result."""


def now():
    # Include suspend time, so waking up never extends a confirmation window.
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def obj(value):
    if not isinstance(value, dict):
        raise ValueError('Expected object')
    return value


def number(value):
    return type(value) in (float, int) and math.isfinite(value)


def readings(stats):
    temperatures = obj(stats.get('temps', {}))
    keys = dict.fromkeys(['edge', 'gpu', 'junction', *temperatures])
    sensor, temperature = next(((k, temperatures[k]['current']) for k in keys
                                if k in temperatures and number(obj(temperatures[k]).get('current'))),
                               ('', None))
    power = obj(stats.get('power', {}))
    watts = power.get('average')
    values = (temperature, watts if number(watts) else power.get('current'),
              obj(stats.get('clockspeed', {})).get('gpu_clockspeed'),
              obj(stats.get('fan', {})).get('speed_current'))
    return sensor, tuple(v if number(v) else None for v in values)


@dataclass(frozen=True)
class Field:
    title: str
    unit: str
    low: int
    high: int
    current: float
    configured: bool
    ratio: int = 1
    voltage: int = 0
    base: int = 0

    def display(self, value):
        return f'{value * self.ratio:g} {self.unit}'


def controls(device_id, system, info, stats, clocks, config):
    """Keep edits in LACT units. Expose only complete, bounded settings."""
    fields = {}
    vendor = device_id.split(':')[0].lower()
    table = obj(clocks.get('table') or {})
    family = table.get('type')
    values = obj(table.get('value') or {})
    overdrive = system.get('amdgpu_overdrive_enabled') is True

    def add(key, title, bounds, current, unit='MHz', floor=None, ceiling=None, ratio=1):
        bounds = obj(bounds or {})
        low, high = bounds.get('min'), bounds.get('max')
        if not all(number(v) and abs(v) < 2 ** 31 for v in (low, high, current)):
            return
        if floor is not None:
            low = max(low, floor)
        if ceiling is not None:
            high = min(high, ceiling)
        low, high = math.ceil(low), math.floor(high)
        if low >= high or not low <= current <= high:
            return
        configured = (obj(config.get(key, {})).get('0') if key.endswith('_offsets')
                      else config.get(key))
        if configured is not None and (not number(configured) or configured != current):
            return
        if unit != 'W' and int(current) != current:
            return
        fields[key] = Field(title, unit, low, high, current, configured is not None, ratio)

    if vendor == '1002' and overdrive and family == 'amd' and values.get('kind') == 'rdna':
        data = obj(values.get('data', {}))
        ranges = obj(data.get('od_range', {}))
        add('voltage_offset', 'Voltage offset', ranges.get('voltage_offset'),
            data.get('voltage_offset'), 'mV', ceiling=0)
        if not data.get('vddc_curve'):
            add('gpu_clock_offsets', 'GPU clock offset', ranges.get('sclk_offset'),
                data.get('sclk_offset'))
            core = obj(data.get('current_sclk_range', {}))
            add('max_core_clock', 'Max GPU clock', ranges.get('sclk'), core.get('max'),
                floor=core.get('min'))
        memory = obj(data.get('current_mclk_range', {}))
        ratio = obj(info.get('drm_info') or {}).get('vram_clock_ratio', 1)
        if number(ratio) and ratio in (1, 2):
            add('max_memory_clock', 'Max VRAM clock', ranges.get('mclk'), memory.get('max'),
                floor=memory.get('min'), ratio=int(ratio))
    if vendor == '10de' and family == 'nvidia':
        for domain, title in [('gpu', 'GPU clock offset (P0)'), ('mem', 'VRAM clock offset (P0)')]:
            if domain == 'gpu' and config.get('nvidia_gpu_vf_curve'):
                continue
            offset = obj(obj(values.get(domain + '_offsets', {})).get('0', {}))
            add(domain + '_clock_offsets', title, offset, offset.get('current'))
        if not obj(config.get('gpu_clock_offsets', {})).get('0'):
            fields.update(curve_fields(values, config))

    power = obj(stats.get('power', {}))
    default = power.get('cap_default')
    if vendor in ('1002', '10de', '8086') and number(default) and default > 0:
        add('power_cap', 'Power limit', {'min': power.get('cap_min'), 'max': power.get('cap_max')},
            power.get('cap_current'), 'W', floor=1,
            ceiling=default if vendor == '1002' and not overdrive else None)
    return fields


def curve_fields(table, config):
    """NVAPI exposes editable frequencies at immutable voltages, indexed sparsely."""
    bounds = obj(obj(table.get('gpu_offsets', {})).get('0', {}))
    low, high = bounds.get('min'), bounds.get('max')
    if type(low) is not int or type(high) is not int or not low < high:
        return {}
    configured = obj(config.get('nvidia_gpu_vf_curve', {}))
    fields = {}
    for point in table.get('gpu_vf_curve', []):
        index, voltage, base, offset = (obj(point).get(k) for k in
                                        ('index', 'voltage', 'base_freq', 'freq_offset'))
        if not all(type(v) is int for v in (index, voltage, base, offset)):
            return {}
        if not (0 <= index <= 255 and voltage > 0 and base > 0 and low <= offset <= high):
            return {}
        stored = configured.get(str(index))
        if stored is not None and (obj(stored).get('voltage') not in (voltage, None)
                                    or stored.get('clockspeed_offset') != offset):
            return {}
        if stored is None and offset:
            return {}  # Another tool owns this curve.
        key = f'vf:{index}'
        if key in fields or base + offset <= 0:
            return {}
        fields[key] = Field(f'{voltage} mV · #{index}', 'MHz', max(1, base + low),
                            base + high, base + offset, stored is not None,
                            voltage=voltage, base=base)
    if any('vf:' + i not in fields for i in configured):
        return {}
    return fields


@dataclass
class Snapshot:
    device: str
    profile: str | None
    config: dict
    fields: dict
    reason: str
    stats: dict

    def merge(self, edits):
        if not edits:
            raise ValueError('No changes')
        merged = deepcopy(self.config)
        if 'gpu_clock_offsets' in edits and any(k.startswith('vf:') for k in edits):
            raise ValueError('Choose a curve or a global GPU offset')
        for key, value in edits.items():
            field = self.fields.get(key)
            if not field or (value is None and not field.configured):
                raise ValueError('Unavailable control')
            if value is not None and (type(value) is not int or not field.low <= value <= field.high):
                raise ValueError('Outside range')
            if field.voltage:
                index = key.split(':')[1]
                curve = merged.setdefault('nvidia_gpu_vf_curve', {})
                if value is None:
                    del curve[index]
                    if not curve:
                        del merged['nvidia_gpu_vf_curve']
                else:
                    curve.setdefault(index, {}).update(voltage=field.voltage,
                                                       clockspeed_offset=value - field.base)
            elif key.endswith('_offsets'):
                if value is None:
                    del merged[key]['0']
                    if not merged[key]:
                        del merged[key]
                else:
                    merged.setdefault(key, {})['0'] = value
            elif value is None:
                del merged[key]
            else:
                merged[key] = value
        return merged


class Client:
    """One bounded local connection per read or trial. Never replay a write."""
    def __init__(self, path=SOCKET, clock=now):
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.clock = clock
        try:
            self.socket.settimeout(2)
            self.socket.connect(path)
            self.reader = self.socket.makefile('rb')
        except Exception:
            self.socket.close()
            raise

    def close(self):
        self.reader.close()
        self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def request(self, command, /, **args):
        payload = {'command': command}
        if args:
            payload['args'] = args
        self.socket.sendall(json.dumps(payload, allow_nan=False).encode() + b'\n')
        line = self.reader.readline(MAX_REPLY + 1)
        if len(line) > MAX_REPLY or not line.endswith(b'\n'):
            raise ValueError('Incomplete LACT reply')
        response = obj(json.loads(line))
        if response.get('status') == 'error':
            raise Rejected()
        if response.get('status') != 'ok' or 'data' not in response:
            raise ValueError('Invalid LACT reply')
        return response['data']

    def devices(self):
        devices = {}
        for item in self.request('list_devices'):
            device = obj(item)['id']
            if not isinstance(device, str) or not device or device in devices:
                raise ValueError('Invalid device')
            devices[device] = str(item.get('name') or device)
        return devices

    def profile(self):
        profiles = obj(self.request('list_profiles', include_state=False))
        name = profiles.get('current_profile')
        if name is not None and not isinstance(name, str):
            raise ValueError('Invalid profile')
        return name, profiles.get('auto_switch') is not False

    def config(self, device):
        data = self.request('get_gpu_config', id=device)
        # GpuConfig::default() serializes with this required boolean.
        return {'fan_control_enabled': False} if data is None else obj(data)

    def snapshot(self, device):
        stats = obj(self.request('device_stats', id=device))
        system = obj(self.request('system_info'))
        if system.get('version') != VERSION:
            return Snapshot(device, None, {}, {}, 'Tuning requires LACT 0.10.2.', stats)
        profile, auto = self.profile()
        if auto:
            return Snapshot(device, profile, {}, {}, 'Turn off automatic profile switching in LACT to edit.', stats)
        info = obj(self.request('device_info', id=device, include_api_info=False))
        try:
            clocks = obj(self.request('device_clocks_info', id=device))
        except Rejected:
            clocks = {}  # Some devices report power limits without a clock table.
        config = self.config(device)
        fields = controls(device, system, info, stats, clocks, config)
        reason = ''
        if device.lower().startswith('1002:') and system.get('amdgpu_overdrive_enabled') is False:
            reason = 'Enable AMD Overdrive in LACT and restart to unlock clock and voltage controls.'
        elif not fields:
            reason = 'No supported tuning controls for this GPU and driver.'
        elif device.lower().startswith('10de:') and not any(f.voltage for f in fields.values()):
            reason = ('Reset the GPU offset to edit the voltage curve.'
                      if config.get('gpu_clock_offsets', {}).get('0')
                      else 'This driver does not expose an editable voltage curve.')
        return Snapshot(device, profile, config, fields, reason, stats)

    def start(self, previous, edits):
        current = self.snapshot(previous.device)
        if (previous.profile != current.profile or previous.config != current.config
                or previous.fields != current.fields or self.profile() != (previous.profile, False)):
            raise Changed()
        config = current.merge(edits)
        start = self.clock()
        duration = self.request('set_gpu_config', id=current.device, config=config)
        if type(duration) is not int or not 1 <= duration <= 86400:
            raise Changed()
        return Trial(self, current, config, start + duration, edits.copy())


@dataclass
class Trial:
    client: Client
    previous: Snapshot
    pending: dict
    deadline: float
    edits: dict

    def check_readback(self, client, keep):
        state = client.snapshot(self.previous.device)
        if state.profile != self.previous.profile or state.config != (self.pending if keep else self.previous.config):
            raise Changed()
        for key, target in self.edits.items():
            field = state.fields.get(key)
            if not field:
                raise Changed()
            if not keep:
                target = self.previous.fields[key].current
            if target is not None and field.current != target:
                raise Changed()

    def finish(self, keep):
        # LACT has one global pending slot, with no transaction ID. Never
        # confirm on reconnect, after expiry or following another writer.
        client, self.client = self.client, None
        if client is None:
            raise Changed()
        with client:
            device = self.previous.device
            profile = (self.previous.profile, False)
            if client.clock() < self.deadline and client.profile() == profile:
                if keep:
                    self.check_readback(client, True)
                if client.config(device) != self.pending:
                    raise Changed()
                if client.clock() < self.deadline - .1:
                    client.request('confirm_pending_config', command='confirm' if keep else 'revert')
                elif keep:
                    raise Changed()
            elif keep:
                raise Changed()
            expected = self.pending if keep else self.previous.config
            # The daemon handles the acknowledgement and rollback asynchronously.
            for _ in range(15):
                if client.profile() != profile:
                    raise Changed()
                if client.config(device) == expected:
                    if not keep:
                        self.check_readback(client, False)
                    return
                time.sleep(.1)
            raise Changed()
