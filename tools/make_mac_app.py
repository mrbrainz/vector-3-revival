"""Makes "Vector 3.app", which opens the app with its own icon and no Terminal window.

    .venv/bin/python tools/make_mac_app.py FOLDER

It is only a way in: the app itself stays in this project folder, and runs with the Python
that ran this. "Open Vector 3.command" goes on working, and is what sets things up.

How it works. The Mac goes by the folder a running program is in. So a copy of Python's own
small starter program is kept inside Vector 3.app: the Mac then sees Vector 3, with its icon and
its notifications (vector3/mac_notify.py), and not "Python". Everything else, the crash guard
too, is started with the usual Python. That starter only works with the Python it came with, so
Vector 3.app takes a new copy by itself after Python has been updated.
"""
import argparse
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The Mac remembers "allow notifications" by this name. Never change the first one.
IDENTIFIER, TRIAL = "local.vector3", "local.vector3.trial"
PYTHONS = ("/opt/homebrew/bin/python3.12", "/usr/local/bin/python3.12",
           "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12")

START = r"""#!/bin/zsh
# Made by tools/make_mac_app.py in the project folder. Opens the app from there.
project=@PROJECT@
python=@PYTHON@
only=$1
here=${0:A:h}
bundle=${here:h:h}

say() {
  # While it is being made nobody opens it, so no alert.
  [[ $only == --prepare ]] && { print -r -- "$1" >&2; exit 1 }
  osascript -e 'on run argv' -e 'display alert "Vector 3 could not open" message (item 1 of argv)' \
    -e 'end run' -- "$1"
  exit 1
}

[[ -f $project/vector3/app.py ]] || say "Its folder is not where it was: $project

Put the folder back, or make this app again."

if ! $python -c "import PySide6, serial, printrun" 2>/dev/null; then
  setup="pen this folder and double-click \"Open Vector 3.command\" once: $project"
  for each in @PYTHONS@; do
    [[ -x $each ]] && say "It is not set up yet. O$setup"
  done
  say "Python 3.12 is missing. Install it from python.org. Then o$setup"
fi

# Python's starter program, in here so that the Mac sees Vector 3 and not Python.
original=$($python -c 'import sys; print(sys.base_exec_prefix)')
original+=/Resources/Python.app/Contents/MacOS/Python
copied=$bundle/Contents/Resources/python_starter
if [[ -f $original ]] && ! cmp -s "$original" "$copied"; then
  rm -f "$copied"
  cp "$original" "$here/new" && codesign -f -s - "$here/new" &&
    mv -f "$here/new" "$here/Vector 3" && cp "$original" "$copied" &&
    codesign -f -s - "$bundle" || rm -f "$here/new" "$copied"
fi 2>/dev/null
[[ $only == --prepare ]] && { [[ -f $copied ]]; exit }

cannot="It has no place to write down what it does, and it needs that to look after the printer:
$project/logs

The disk may be full, or that folder may be locked."
cd "$project" 2>/dev/null || say "The Mac does not let it into its folder: $project"
mkdir -p logs 2>/dev/null || say "$cannot"
{ : >> logs/app.log } 2>/dev/null || say "$cannot"

# vector3/app.py takes this file away once its window is there, or once it has said itself why it
# cannot open. If it ends before that, for any reason, this says so.
opening=$(mktemp -t vector3-opening) && export VECTOR3_OPENING=$opening
watch() {
  while [[ -e $opening ]] && kill -0 $1; do sleep 0.3; done
  [[ -e $opening ]] || exit
  rm -f "$opening"
  pressed=$(osascript -e 'on run argv' -e 'set answers to {"Show the file in Finder", "OK"}' \
    -e 'display alert "Vector 3 could not open" message (item 1 of argv) buttons answers default button "OK"' \
    -e 'return button returned of result' -e 'end run' -- \
    "Try once more. If it happens again, the reason is at the end of the file app.log.")
  [[ $pressed == Show* ]] && open -R "$project/logs/app.log"
}
[[ -n $opening ]] && watch $$ > /dev/null 2>&1 < /dev/null &

if [[ -f $copied ]]; then
  export __PYVENV_LAUNCHER__=$python VECTOR3_APP="$here/Vector 3"
  # The Mac asks once whether Vector 3 may send notifications. See vector3/mac_notify.py.
  "$VECTOR3_APP" vector3/mac_notify.py ask > /dev/null 2>&1 < /dev/null &
  exec "$here/Vector 3" -m vector3.app >> logs/app.log 2>&1 < /dev/null
fi
# Better with Python's name and icon than not at all.
exec $python -m vector3.app >> logs/app.log 2>&1 < /dev/null
"""


def make(folder, project=ROOT, python=sys.executable, pythons=PYTHONS):
    """Make Vector 3.app in this folder. Returns its path. Only ever replaces one it made."""
    folder, project = Path(folder).resolve(), Path(project).resolve()
    app = folder / "Vector 3.app"
    if app.exists() and not _is_ours(app):
        raise SystemExit(f"There is another Vector 3.app in {folder}, not made by this. It was "
                         "left alone.")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".vector3-") as temporary:
        new = Path(temporary) / app.name
        inside = new / "Contents"
        (inside / "MacOS").mkdir(parents=True)
        (inside / "Resources").mkdir()
        values = {"PROJECT": shlex.quote(str(project)), "PYTHONS": shlex.join(pythons),
                  "PYTHON": shlex.quote(python)}
        start = re.sub("@([A-Z]+)@", lambda name: values[name[1]], START)   # in one go
        (inside / "MacOS" / "start").write_text(start, encoding="utf-8")
        (inside / "MacOS" / "start").chmod(0o755)
        (inside / "Info.plist").write_bytes(plistlib.dumps(_about(project)))
        _icon(inside / "Resources" / "icon.icns")
        if subprocess.run([inside / "MacOS" / "start", "--prepare"]).returncode:
            print("This Python has no starter program to copy, so the app will show Python's name "
                  "and icon.")
        if app.exists():
            shutil.rmtree(app)
        os.replace(new, app)
    return app


def _is_ours(app):
    try:
        about = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
        return about["CFBundleIdentifier"] in (IDENTIFIER, TRIAL)
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException):
        return False


def _about(project):
    # A second copy of the project, made with "git worktree", must not pass for the real app.
    trial = (project / ".git").is_file()
    return {
        "CFBundleIdentifier": TRIAL if trial else IDENTIFIER,
        "CFBundleName": "Vector 3", "CFBundleDisplayName": "Vector 3",
        "CFBundleExecutable": "start", "CFBundleIconFile": "icon", "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": "1.0", "CFBundleVersion": "1",
        "NSHighResolutionCapable": True,
        # "start" is a script, so without this a Mac may offer to install Rosetta.
        "LSArchitecturePriority": [os.uname().machine],
        # The heaters are watched from this app: the Mac must not slow it down when out of sight.
        "LSAppNapIsDisabled": True,
    }


def _icon(path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    from PySide6.QtWidgets import QApplication

    from vector3 import style
    QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory(suffix=".iconset") as pictures:
        for size in 16, 32, 128, 256:
            for scale, end in (1, ""), (2, "@2x"):
                picture = style.app_icon().pixmap(size * scale, size * scale)
                picture.setDevicePixelRatio(1)
                picture.save(f"{pictures}/icon_{size}x{size}{end}.png")
        subprocess.run(["iconutil", "-c", "icns", "-o", path, pictures], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Make Vector 3.app.")
    parser.add_argument("folder", help="where to put it")
    print("Made:", make(parser.parse_args().folder))
