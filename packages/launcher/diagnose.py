#!/usr/bin/python3
"""Emit only fixed categories, line numbers and fingerprints from a private build."""
from collections import deque
from hashlib import sha256
import re
import sys


def fingerprint(name):
    return sha256(name.encode()).hexdigest()[:12]


def summary(lines):
    last = 'setup'
    errors = deque(maxlen=12)
    for line in lines:
        if line.startswith('+ '):
            for phase in ('cargo fmt', 'cargo clippy', 'cargo test', 'cargo build',
                          'unittest', 'rustup', 'godot'):
                if phase in line:
                    last = phase
                    break
        for category in ('TypeError', 'ModuleNotFoundError', 'PermissionError', 'FileNotFoundError',
                         'RuntimeError', 'ValueError', 'ImportError', 'AttributeError',
                         'AssertionError', 'TimeoutExpired', 'HTTPError', 'URLError',
                         'No matching distribution', 'No space left', 'No such file',
                         'error while loading shared libraries', 'test result: FAILED',
                         'SCRIPT ERROR', 'Could not resolve', 'checksum', 'timed out'):
            if category in line and category not in errors:
                errors.append(category)
        frame = re.search(r'File "/work/(.+?\.py)", line ([0-9]{1,6})', line)
        if frame:
            errors.append(f'frame {fingerprint(frame[1])} line {frame[2]}')
        test = re.search(r'^(?:FAIL|ERROR): ([a-zA-Z0-9_]+) \(|^test (.+?) \.\.\. FAILED', line)
        if test:
            errors.append('test ' + fingerprint(test[1] or test[2]))
        missing = re.search(r'(lib[\w.-]+\.so(?:\.\d+)*): cannot open shared object file', line)
        if missing:
            errors.append('dependency ' + fingerprint(missing[1]))
        match = re.match(r'error\[(E[0-9]{4})\]', line)
        if match:
            errors.append(match[1])
    return f'last phase {last}, diagnostics ' + ', '.join(errors)


if __name__ == '__main__':
    print('Launcher Beta: ' + summary(sys.stdin))
