"""Which printer this person chose, and the folder with their own settings.

It is kept in printer.toml. See ports.py for how it is found on USB.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path



def _settings():
    """The person's own folder. A second copy of the project, made with "git worktree" to
    work on the app, never gets it: a trial there once overwrote a measured bed height."""
    if os.environ.get("VECTOR3_SETTINGS"):
        return Path(os.environ["VECTOR3_SETTINGS"])
    if (Path(__file__).resolve().parents[1] / ".git").is_file():
        return Path(tempfile.gettempdir()) / "vector3-trial-settings"
    return Path.home() / "Library" / "Application Support" / "Vector 3"


SETTINGS = _settings()
PRINTER_FILE = SETTINGS / "printer.toml"


@dataclass(frozen=True)
class Device:
    """Something on USB that could be the printer."""
    port: str
    serial: str = ""            # of its USB chip, "" if it has none
    vid: int = 0                # the maker and model of that chip
    pid: int = 0
    name: str = ""              # what it calls itself
    twin: bool = False          # another one like it had the same serial number

    @property
    def label(self):
        at = self.port.removeprefix("/dev/cu.")
        return f"{self.name} ({at})" if self.name else at

    @property
    def by_port(self):
        """Nothing but its USB socket tells it from another one."""
        return self.twin or not self.serial

    @property
    def key(self):
        """A file name for what belongs to this printer and no other."""
        who = [self.vid, self.pid, self.serial, self.port if self.by_port else ""]
        plain = re.sub(r"[^A-Za-z0-9]+", "-", self.serial or self.port.removeprefix("/dev/cu."))
        # The short sum keeps apart what looks the same in a file name.
        return f"{plain.strip('-')[:40]}-{hashlib.sha256(json.dumps(who).encode()).hexdigest()[:8]}"


def write_choice(device):
    # A JSON string is also a TOML one.
    write(PRINTER_FILE, "# The printer chosen in the Vector 3 app. Delete this file "
          "to choose again.\n" + "".join(
              f"{key} = {json.dumps(getattr(device, key), ensure_ascii=False)}\n"
              for key in ("port", "serial", "vid", "pid", "name", "twin")))


def remembered():
    """The Device chosen earlier, or None. A file that makes no sense means: choose again."""
    try:
        kept = tomllib.loads(PRINTER_FILE.read_text(encoding="utf-8"))
        device = Device(**{key: kept[key] for key in ("port", "serial", "vid", "pid", "name")},
                        twin=kept.get("twin", False))
    except (OSError, ValueError, KeyError):
        return None
    right = all(isinstance(text, str) for text in (device.port, device.serial, device.name)) \
        and all(type(number) is int for number in (device.vid, device.pid)) \
        and type(device.twin) is bool
    return device if right and device.port else None


def write(path, text):
    """All or nothing: after a crash the file is either the old one or the new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with open(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
