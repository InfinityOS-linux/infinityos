"""Update InfinityOS's per-user npm install outside interactive AI sessions."""

import json
import re
import subprocess
import tempfile
from pathlib import Path


PACKAGE = Path("lib/node_modules/opencode-ai")
BINARY = Path("bin/opencode.exe")
MARKER = ".infinityos-managed"
# InfinityTerminal supplies the v1 provider and tool permission schema.
SPEC = "opencode-ai@^1.19.5"


def version(value):
    if isinstance(value, str) and re.fullmatch(r"1\.[0-9]+\.[0-9]+", value):
        return tuple(map(int, value.split(".")))
    return ()


def installed(prefix):
    package = prefix / PACKAGE
    link = prefix / "bin/opencode"
    if (package.is_symlink() or not link.is_symlink()
            or link.resolve() != package / BINARY or not link.is_file()):
        return None
    data = json.loads((package / "package.json").read_text())
    if isinstance(data, dict) and data.get("name") == "opencode-ai" and version(data.get("version")):
        return data["version"]
    return None


def update(home):
    prefix = home / ".local"
    package = prefix / PACKAGE
    current = installed(prefix)
    if not current:
        return
    if not (package / MARKER).is_file():
        # Older InfinityOS installs pinned exactly 1.19.5 and had no marker.
        profile = home / ".config/infinityos"
        if current != "1.19.5" or not any((profile / name).is_file()
                                          for name in ("local-ai-model", "local-ai-manual")):
            return

    npm = ["/usr/bin/npm", "--no-update-notifier", "--fetch-retries=1"]
    releases = json.loads(subprocess.check_output(
        [*npm, "view", SPEC, "version", "--json"], cwd=home, timeout=120))
    if not isinstance(releases, list):
        releases = [releases]
    latest = max(releases, key=version, default=None)
    if version(latest) <= version(current):
        return

    # Stage on the same filesystem. The npm symlink stays valid throughout
    # the exchange and existing processes keep their original executable.
    with tempfile.TemporaryDirectory(prefix=".opencode-", dir=package.parent) as temp:
        stage = Path(temp)
        subprocess.run([*npm, "install", "--global", "--prefix", temp, "--no-audit",
                        "--no-fund", f"opencode-ai@{latest}"], cwd=stage, check=True, timeout=600)
        candidate = stage / PACKAGE
        if installed(stage) != latest:
            raise RuntimeError("Unexpected OpenCode package or executable")
        reported = subprocess.check_output(
            [stage / "bin/opencode", "--version"], cwd=stage, text=True, timeout=20,
            env={"HOME": temp, "PATH": "/usr/bin:/bin", "OPENCODE_DISABLE_AUTOUPDATE": "1"})
        if reported.strip() != latest:
            raise RuntimeError("OpenCode did not report the expected version")
        (candidate / MARKER).touch()
        if installed(prefix) == current:
            subprocess.run(["/usr/bin/mv", "--exchange", "--no-copy", "-T",
                            candidate, package], check=True)


if __name__ == "__main__":
    update(Path.home())
