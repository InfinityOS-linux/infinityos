"""Shared input validation for the local administrator on the installed system."""
import re
from pathlib import Path

FACES = Path(__file__).resolve().parent / 'avatars'
AVATARS = {
    'duck': 'Chroma Duck', 'chad': 'Chroma Chad', 'cat': 'DJ Meow', 'frog': 'Prince Ribbit',
    'capy': 'Zen Capy', 'toast': 'Turbo Toast', 'ufo': 'Cosmic Visitor', 'ghost': 'Espresso Ghost',
}
NAME = re.compile(r'[a-z][a-z0-9_-]{0,30}')


def reserved_names():
    reserved = {'root', 'liveuser', 'nobody', 'default', 'admin', 'guest'}
    for path in ('/etc/passwd', '/etc/group'):
        reserved.update(row.split(':', 1)[0] for row in Path(path).read_text().splitlines())
    return reserved


def available_faces():
    return [face for face in AVATARS if (FACES / (face + '.jpg')).is_file()]


def problem(username, password, reserved):
    if not isinstance(username, str) or not NAME.fullmatch(username):
        return 'name'
    if username in reserved:
        return 'reserved'
    if (not isinstance(password, str) or not 8 <= len(password) <= 128 or
            not password.isprintable() or not password.strip()):
        return 'password'
    return None


def validate(account):
    if not isinstance(account, dict) or set(account) != {'username', 'password', 'avatar'}:
        raise ValueError('Missing account information.')
    username, password, avatar = account['username'], account['password'], account['avatar']
    if problem(username, password, reserved_names()) or avatar not in available_faces():
        raise ValueError('Invalid account information.')
    return username, avatar, password
