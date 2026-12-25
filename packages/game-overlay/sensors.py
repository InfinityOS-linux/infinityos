# SPDX-License-Identifier: GPL-3.0-or-later
"""One low-frequency worker per active overlay. Missing counters stay unknown."""
import ctypes as ct
import json
from pathlib import Path
import re
import threading
import time


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ''


def number(path, divisor=1):
    try:
        return round(int(read(path)) / divisor, 2)
    except ValueError:
        return None


def memory(text):
    data = dict(re.findall(r'^(MemTotal|MemAvailable):\s+(\d+)', text, re.M))
    if len(data) != 2:
        return {}
    total = int(data['MemTotal'])
    return {'ram': (total - int(data['MemAvailable'])) / 2**20, 'ramTotal': total / 2**20}


def times(line):
    values = list(map(int, line.split()[1:9]))
    return sum(values), sum(values[3:5])


def utilization(old, new):
    if old is None or new[0] <= old[0]:
        return None
    return max(0, min(100, 100 * (1 - (new[1] - old[1]) / (new[0] - old[0]))))


def amd(card):
    device = card / 'device'
    hw = next((device / 'hwmon').glob('hwmon*'), device)
    clock = number(hw / 'freq1_input', 10**6)
    if clock is None:
        match = re.search(r'(\d+)Mhz\s+\*', read(device / 'pp_dpm_sclk'), re.I)
        clock = int(match[1]) if match else None
    return {'gpuName': read(device / 'product_name') or f'AMD Radeon · {card.name}',
            'gpu': number(device / 'gpu_busy_percent'), 'gpuTemp': number(hw / 'temp1_input', 1000),
            'gpuClock': clock, 'gpuWatts': number(hw / 'power1_average', 10**6),
            'vram': number(device / 'mem_info_vram_used', 2**30),
            'vramTotal': number(device / 'mem_info_vram_total', 2**30)}


class Nvidia:
    """NVML is shipped separately from the command-line tools on Fedora."""
    def __init__(self):
        self.lib = ct.CDLL('libnvidia-ml.so.1')
        if self.lib.nvmlInit_v2():
            raise OSError('NVML unavailable')
        count = ct.c_uint()
        self.devices = []
        if not self.lib.nvmlDeviceGetCount_v2(ct.byref(count)):
            for index in range(count.value):
                dev = ct.c_void_p()
                if not self.lib.nvmlDeviceGetHandleByIndex_v2(index, ct.byref(dev)):
                    self.devices.append(dev)

    def sample(self, dev):
        name = ct.create_string_buffer(128)
        self.lib.nvmlDeviceGetName(dev, name, len(name))
        data = {'gpuName': name.value.decode(errors='replace') or 'NVIDIA'}
        rates = (ct.c_uint * 2)()
        if not self.lib.nvmlDeviceGetUtilizationRates(dev, rates):
            data['gpu'] = rates[0]
        mem = (ct.c_ulonglong * 3)()
        if not self.lib.nvmlDeviceGetMemoryInfo(dev, mem):
            data.update(vramTotal=mem[0]/2**30, vram=mem[2]/2**30)
        for key, fn, args, divisor in [('gpuTemp', 'Temperature', [0], 1),
                                       ('gpuClock', 'ClockInfo', [0], 1),
                                       ('gpuWatts', 'PowerUsage', [], 1000)]:
            value = ct.c_uint()
            if not getattr(self.lib, 'nvmlDeviceGet'+fn)(dev, *args, ct.byref(value)):
                data[key] = value.value / divisor
        return data


def controller_readings(devices, up):
    """Report exact charge only for devices with a percentage gauge."""
    levels = up.DeviceLevel
    names = {levels.CRITICAL: 'Critical', levels.LOW: 'Low', levels.NORMAL: 'Normal',
             levels.HIGH: 'High', levels.FULL: 'Full'}
    pads = []
    for device in devices:
        p = device.props
        if p.kind != up.DeviceKind.GAMING_INPUT or not p.is_present:
            continue
        level = p.battery_level
        if level == levels.NONE and 0 <= p.percentage <= 100:
            label, low = f'{p.percentage:.0f}%', p.percentage <= 20
        elif level in names:
            label, low = names[level], level in (levels.CRITICAL, levels.LOW)
        else:
            continue
        pads.append(dict(label=label, low=low, charging=p.state == up.DeviceState.CHARGING))
    return pads


def monitor_controllers(source):
    # UPower may be slow or absent. Never stall the one-second hardware sampler.
    try:
        import gi
        gi.require_version('UPowerGlib', '1.0')
        from gi.repository import GLib, UPowerGlib
    except (ImportError, ValueError):
        return
    while True:
        try:
            client = UPowerGlib.Client.new()
            source.pads = controller_readings(client.get_devices2(), UPowerGlib) if client else []
        except GLib.Error:
            source.pads = []
        time.sleep(10)


class Sensors:
    def __init__(self, root=Path('/')):
        self.pads = []
        self.proc = root / 'proc'
        self.sys = root / 'sys'
        self.last = self.energy = None
        self.cpu = next((s.split(':', 1)[1].strip() for s in read(self.proc / 'cpuinfo').splitlines()
                         if s.startswith('model name') and ':' in s), 'Processor')
        self.temps, self.power = [], []
        for hw in (self.sys / 'class/hwmon').glob('hwmon*'):
            if read(hw / 'name') in ('coretemp', 'k10temp', 'zenpower', 'cpu_thermal'):
                self.temps.extend(hw.glob('temp*_input'))
                self.power.extend(hw.glob('power*_average'))
        self.rapl = next((p for p in (self.sys / 'class/powercap').glob('intel-rapl:*')
                          if read(p / 'name').startswith('package-')), None)
        self.cards = [c for c in (self.sys / 'class/drm').glob('card[0-9]*') if c.name[4:].isdigit()]
        self.nv = None
        if any(read(c / 'device/vendor') == '0x10de' for c in self.cards):
            try:
                self.nv = Nvidia()
            except (OSError, AttributeError):
                pass

    def sample(self):
        new = times(read(self.proc / 'stat').partition('\n')[0])
        data = dict(pads=self.pads, cpuName=self.cpu, cpu=utilization(self.last, new),
                    **memory(read(self.proc / 'meminfo')))
        self.last = new
        clocks = [float(v) for v in re.findall(r'cpu MHz\s+: ([0-9.]+)', read(self.proc / 'cpuinfo'))]
        if not clocks:
            clocks = [v for p in (self.sys / 'devices/system/cpu/cpufreq').glob('policy*/scaling_cur_freq')
                      if (v := number(p, 1000)) is not None]
        if clocks:
            data['cpuClock'] = sum(clocks) / len(clocks)
        data['cpuTemp'] = max((v for p in self.temps if (v := number(p, 1000)) is not None), default=None)
        data['cpuWatts'] = next((v for p in self.power if (v := number(p, 10**6)) is not None), None)
        if self.rapl and (energy := number(self.rapl / 'energy_uj')) is not None:
            now = time.monotonic()
            if self.energy and energy >= self.energy[0]:
                data['cpuWatts'] = (energy - self.energy[0]) / (now - self.energy[1]) / 10**6
            self.energy = (energy, now)
        gpus = []
        for card in self.cards:
            vendor = read(card / 'device/vendor')
            if vendor == '0x1002':
                gpus.append(amd(card))
            elif vendor == '0x8086':
                gpus.append({'gpuName': 'Intel · ' + card.name,
                             'gpuClock': number(card / 'gt_cur_freq_mhz')})
        if self.nv:
            gpus.extend(self.nv.sample(dev) for dev in self.nv.devices)
        if gpus:
            data.update(max(gpus, key=lambda g: (g.get('gpu') or 0, g.get('vram') or 0)))
        return data


if __name__ == '__main__':
    source = Sensors()
    threading.Thread(target=monitor_controllers, args=(source,), daemon=True).start()
    while True:
        try:
            print(json.dumps(source.sample(), allow_nan=False), flush=True)
        except BrokenPipeError:
            break
        time.sleep(1)
