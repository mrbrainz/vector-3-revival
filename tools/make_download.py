"""Makes the Mac download: a disk image with a Vector 3.app that needs nothing else on the Mac.

    .venv/bin/python tools/make_download.py FOLDER              # to try: another name, "Trial"
    .venv/bin/python tools/make_download.py FOLDER --release    # to give to people

FOLDER gets one disk image for Macs with an Apple chip, and one for Intel. (--chip apple, --chip
intel: only that one.) The parts are fetched once, into FOLDER/parts, and each must be exactly the one
named below. Needs Apple's command line tools, for clang, lipo and codesign.

How it works. An ordinary, whole Python goes into the app, with this project's files beside it. So the
crash guard is started in the same way as from the project folder. The Mac goes by the folder that a
running program is in, so a copy of the Python program is Contents/MacOS/Vector 3. Contents/MacOS/start
opens it, by way of start.sh. Nothing is ever written inside the app: that would break its signature.

The signature is one without an account at Apple, so the Mac asks before it opens it the first time.
"""
import argparse
import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

from make_mac_app import IDENTIFIER, ROOT, TRIAL, _icon

VERSION = "1.0"
OLDEST_MAC = "26.0"         # parts of PySide6 are made for this one
PYTHON = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
# (where from, its SHA-256)
FOR_BOTH = (
    ("pyserial==3.5", "pyserial-3.5-py2.py3-none-any.whl",
     "c4451db6ba391ca6ca299fb3ec7bae67a5c55dde170964c7a14ceefec02f2cf0"),
    ("pyobjc-core==13.1", "pyobjc_core-13.1-cp312-cp312-macosx_10_13_universal2.whl",
     "0882594c79adee620a30dcb9ef370dcc2d40c43d5039aa44432b2d36b5af00ff"),
    ("PySide6_Essentials==6.12.1", "pyside6_essentials-6.12.1-cp310-abi3-macosx_14_0_universal2.whl",
     "57145211a3d42fef0e03053e2e95558e9f46e719a7144533b04d50820666c66c"),
    ("shiboken6==6.12.1", "shiboken6-6.12.1-cp310-abi3-macosx_14_0_universal2.whl", "65674daaf4722d392c7d01859bf26a38e878a7a7d9d49ae2a8eba49ff70df084"),
)
CHIPS = {
    "apple": ("arm64", "Apple chip", (
        (PYTHON, "cpython-3.12.16+20261215-aarch64-apple-darwin-install_only_stripped.tar.gz",
         "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"),
        ("Printrun==2.2.0", "Printrun-2.2.0-cp312-cp312-macosx_11_0_arm64.whl",
         "9441db141bd9612fdd0a318d1762bfa34a8062d165bd656e2d4f1c77664e0fa0"))),
    "intel": ("x86_64", "Intel", (
        (PYTHON, "cpython-3.12.16+20261215-x86_64-apple-darwin-install_only_stripped.tar.gz",
         "c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995"),
        ("Printrun==2.2.0", "Printrun-2.2.0-cp312-cp312-macosx_10_13_x86_64.whl",
         "e91378081732b0d0f8c6f6a7e17c9e66ead2a976137f6c5a3657aee6907a980f"))),
}

# What this app uses of Qt. What these need themselves is found by looking.
QT = ("QtCore.abi3.so", "QtGui.abi3.so", "QtWidgets.abi3.so", "Qt/plugins/platforms/libqcocoa.dylib",
      "Qt/plugins/platforms/libqoffscreen.dylib", "Qt/plugins/styles/libqmacstyle.dylib",
      "Qt/plugins/imageformats/libqsvg.dylib")
NOT_FROM_PYTHON = ("include", "share", "bin", "lib/pkgconfig", "lib/tcl*", "lib/tk*", "lib/itcl*",
                   "lib/thread*", "lib/libtcl*", "lib/libpython*", "lib/python3.12/idlelib",
                   "lib/python3.12/tkinter", "lib/python3.12/turtledemo", "lib/python3.12/lib2to3",
                   "lib/python3.12/ensurepip", "lib/python3.12/pydoc_data", "lib/python3.12/test",
                   "lib/python3.12/config-*", "lib/python3.12/lib-dynload/_tkinter*",
                   "lib/python3.12/site-packages/*")

OPENER = r"""
#include <mach-o/dyld.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
/* A real program, as the Mac trusts a script less. It only hands over to start.sh. */
int main(void) {
    char asked[4096], real[4096];
    unsigned size = sizeof asked;
    if (_NSGetExecutablePath(asked, &size) || !realpath(asked, real)) return 1;
    char *end = strstr(real, "/MacOS/start");
    if (!end || strlen(real) + 32 > sizeof real) return 1;
    strcpy(end, "/Resources/start.sh");
    execl("/bin/zsh", "zsh", "-f", real, (char *)0);
    return 1;
}
"""

START = r"""# Opens the app from inside Vector 3.app. Made by tools/make_download.py.
inside=${0:A:h:h}
bundle=${inside:h}

say() {
  [[ -n $opening ]] && rm -f "$opening"         # told here, so not once more by watch
  [[ $QT_QPA_PLATFORM == offscreen ]] && { print -r -- "$1" >&2; exit 1 }
  osascript -e 'on run argv' -e 'display alert (item 1 of argv) message (item 2 of argv)' \
    -e 'end run' -- "Vector 3 could not open" "$1"
  exit 1
}

# In the disk image a link to Applications lies beside it. "Translocation": the Mac runs a hidden
# copy, until the person has moved it. Either can go away during a print.
if [[ -L ${bundle:h}/Applications || $bundle == */AppTranslocation/* ]]; then
  say "First drag Vector 3 to your Applications folder. Then open it from there."
fi

logs=$HOME/Library/Logs/Vector\ 3
cannot="It has no place to write down what it does, and it needs that to look after the printer:
$logs

The disk may be full, or that folder may be locked."
mkdir -p "$logs" 2>/dev/null || say "$cannot"
{ : >> "$logs/app.log" } 2>/dev/null || say "$cannot"

# vector3/app.py takes this file away once its window is there, or once it has said itself why it
# cannot open. If it ends before that, for any reason, this says so.
opening=$(mktemp -t vector3-opening) && export VECTOR3_OPENING=$opening
watch() {
  while [[ -e $opening ]] && kill -0 $1; do sleep 0.3; done
  [[ -e $opening ]] || exit
  rm -f "$opening"
  [[ $QT_QPA_PLATFORM == offscreen ]] && exit
  pressed=$(osascript -e 'on run argv' -e 'set answers to {"Show the file in Finder", "OK"}' \
    -e 'display alert "Vector 3 could not open" message (item 1 of argv) buttons answers default button "OK"' \
    -e 'return button returned of result' -e 'end run' -- \
    "Try once more. If it happens again, the reason is at the end of the file app.log.")
  [[ $pressed == Show* ]] && open -R "$logs/app.log"
}
[[ -n $opening ]] && watch $$ > /dev/null 2>&1 < /dev/null &

# Only what is inside counts, whatever else this Mac has, and nothing is written in here.
unset PYTHONPATH PYTHONSTARTUP __PYVENV_LAUNCHER__
export PYTHONHOME=$inside/Resources/python PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export VECTOR3_LOGS=$logs VECTOR3_APP="$inside/MacOS/Vector 3"
cd "$inside/Resources/app" || say "A part of the app is missing. Download it again, and drag the new one to your Applications folder."
# The Mac asks once whether Vector 3 may send notifications. See vector3/mac_notify.py.
"$VECTOR3_APP" vector3/mac_notify.py ask > /dev/null 2>&1 < /dev/null &
exec "$VECTOR3_APP" -m vector3.app >> "$logs/app.log" 2>&1 < /dev/null
"""


def run(*words, **more):
    done = subprocess.run([str(word) for word in words], capture_output=True, text=True, **more)
    if done.returncode:
        raise SystemExit(f"This failed: {' '.join(map(str, words))[:300]}\n{done.stderr[-2000:]}")
    return done.stdout


def part(where, name, right, folder):
    """The path of a part, fetched if it is not there yet. Never one with another sum."""
    path = folder / name
    if not path.exists():
        address = where + name.replace("+", "%2B") if where.startswith("https:") else _at_pypi(where, name)
        print("Fetching", name)
        folder.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(address, timeout=60) as found:
            new = path.with_suffix(".new")
            new.write_bytes(found.read())
            new.rename(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != right:
        raise SystemExit(f"{path} is not the file that it should be. Nothing was made.")
    return path


def _at_pypi(what, name):
    import json
    project, version = what.split("==")
    with urllib.request.urlopen(f"https://pypi.org/pypi/{project}/{version}/json", timeout=60) as page:
        return next(each["url"] for each in json.load(page)["urls"] if each["filename"] == name)


def programs(folder):
    """Every compiled file in it, each once."""
    for path in sorted(folder.rglob("*")):
        if path.is_file() and not path.is_symlink():
            with open(path, "rb") as file:
                if file.read(4) in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
                    yield path


def trim_qt(pyside):
    """Keep what QT names and what that needs."""
    keep, look = set(), [pyside / each for each in QT]
    while look:
        path = look.pop().resolve()
        if path in keep:
            continue
        keep.add(path)
        for name in re.findall(r"^\s+@\w+/(\S+)", run("otool", "-L", path), re.M):
            for place in (pyside, pyside / "Qt" / "lib", path.parent):
                if (place / name).exists():
                    look.append(place / name)
                    break
    kept_frameworks = {parent for path in keep for parent in path.parents if parent.suffix == ".framework"}
    root = pyside.resolve()
    for path in sorted(root.rglob("*"), key=lambda path: -len(path.parts)):
        if any(parent in kept_frameworks for parent in path.parents) or path in kept_frameworks:
            continue
        if path.is_symlink() or path.is_file():
            if path.resolve() not in keep and not (path.parent == root and path.suffix == ".py"):
                path.unlink()
        elif not any(path.iterdir()):
            path.rmdir()
    for headers in [*root.rglob("Headers")]:
        headers.unlink() if headers.is_symlink() else shutil.rmtree(headers)


def assemble(app, chip, parts, release):
    arch, _, own = CHIPS[chip]
    inside, resources = app / "Contents", app / "Contents" / "Resources"
    (inside / "MacOS").mkdir(parents=True)
    paths = [part(*each, parts) for each in (*own, *FOR_BOTH)]
    with tarfile.open(paths[0]) as python:
        python.extractall(resources, filter="tar")
    python = resources / "python"
    shutil.copy2((python / "bin" / "python3.12").resolve(), inside / "MacOS" / "Vector 3")
    for each in NOT_FROM_PYTHON:
        for path in python.glob(each):
            shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    packages = python / "lib" / "python3.12" / "site-packages"
    for wheel in paths[1:]:
        with zipfile.ZipFile(wheel) as file:
            file.extractall(packages)
    for each in packages.glob("*.data"):
        shutil.rmtree(each)
    trim_qt(packages / "PySide6")
    for name in "vector3", "printer", "docs":
        kept = subprocess.run(["git", "ls-files", "-z", name], cwd=ROOT, capture_output=True, check=True)
        for each in filter(None, kept.stdout.decode().split("\0")):
            if name == "vector3" or each in ("docs/guide.md", "printer/vector3_template_do_not_import.ini"):
                (resources / "app" / each).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / each, resources / "app" / each)
    licences(resources, packages)
    (resources / "start.sh").write_text(START, encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "start.c"
        source.write_text(OPENER)
        run("clang", "-Os", "-arch", arch, f"-mmacosx-version-min={OLDEST_MAC}", "-o",
            inside / "MacOS" / "start", source)
    _icon(resources / "icon.icns")
    (inside / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": IDENTIFIER if release else TRIAL,
        "CFBundleName": "Vector 3", "CFBundleDisplayName": "Vector 3",
        "CFBundleExecutable": "start", "CFBundleIconFile": "icon", "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": VERSION, "CFBundleVersion": "1",
        "LSMinimumSystemVersion": OLDEST_MAC, "NSHighResolutionCapable": True,
        "LSArchitecturePriority": [arch],
        # The heaters are watched from this app: the Mac must not slow it down when out of sight.
        "LSAppNapIsDisabled": True}))
    for path in programs(inside):
        if len(run("lipo", "-archs", path).split()) > 1:
            run("lipo", path, "-thin", arch, "-output", path)
    # So that it opens as fast as from the project folder, though nothing may be written later.
    env = {**os.environ, "PYTHONHOME": str(python)}
    run(inside / "MacOS" / "Vector 3", "-m", "compileall", "-q", "-f", "--invalidation-mode",
        "unchecked-hash", python / "lib", resources / "app", env=env)
    outside(app)
    for path in programs(inside):
        run("codesign", "-f", "-s", "-", path)
    for framework in packages.rglob("*.framework"):
        run("codesign", "-f", "-s", "-", framework)
    run("codesign", "-f", "-s", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)


def licences(resources, packages):
    folder = resources / "licences"
    shutil.copytree(ROOT / "tools" / "licences", folder)
    shutil.copyfile(ROOT / "LICENSE", folder / "Vector 3 (GPL 3 or later).txt")
    shutil.copyfile(next(packages.glob("Printrun-*/COPYING")), folder / "Printrun (GPL 3).txt")
    shutil.copyfile(resources / "python" / "lib" / "python3.12" / "LICENSE.txt", folder / "Python.txt")


def outside(app):
    """Refuse to make an app that needs something from this Mac."""
    for path in programs(app):
        if path.suffix == "" and "MacOS" in path.parts or path.suffix in (".so", ".dylib"):
            for name in re.findall(r"^\s+(/\S+)", run("otool", "-L", path), re.M):
                if not name.startswith(("/usr/lib/", "/System/")):
                    raise SystemExit(f"{path} needs {name}, which is outside the app.")
    for path in app.rglob("*"):
        if path.is_symlink() and not path.resolve().is_relative_to(app.resolve()):
            raise SystemExit(f"{path} points outside the app.")


def pack(folder, image):
    """The folder as a disk image. The Mac sometimes keeps the new image open: then let go of it."""
    run("hdiutil", "create", "-quiet", "-fs", "APFS", "-format", "ULFO", "-volname", "Vector 3",
        "-srcfolder", folder, image)
    for left in reversed(range(20)):
        disks = opened(image)
        if not disks:
            break
        if not left:
            raise SystemExit(f"The Mac does not let go of {image}. Restart it, and try again.")
        for disk in disks:
            subprocess.run(["hdiutil", "detach", "-quiet", disk], capture_output=True)
        time.sleep(1)
    run("hdiutil", "verify", "-quiet", image)


def opened(image):
    """The disks by which the Mac has this image open."""
    found = plistlib.loads(run("hdiutil", "info", "-plist").encode())["images"]
    return [min((each["dev-entry"] for each in one["system-entities"]), key=len)
            for one in found if Path(one["image-path"]).resolve() == image.resolve()]


def make(folder, chip, release=False):
    """Returns the disk image."""
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"Vector 3 ({CHIPS[chip][1]}{'' if release else ', Trial'}).dmg"
    with tempfile.TemporaryDirectory(dir=folder, prefix=".vector3-") as temporary:
        image = Path(temporary) / "image"
        assemble(image / "Vector 3.app", chip, folder / "parts", release)
        (image / "Applications").symlink_to("/Applications")
        pack(image, Path(temporary) / "new.dmg")
        os.replace(Path(temporary) / "new.dmg", folder / name)
    return folder / name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Make the Mac download.")
    parser.add_argument("folder", help="where to put it")
    parser.add_argument("--chip", choices=CHIPS, action="append", help="only this one")
    parser.add_argument("--release", action="store_true", help="with the real name, to give to people")
    given = parser.parse_args()
    for each in given.chip or CHIPS:
        print("Made:", made := make(given.folder, each, given.release), f"{made.stat().st_size / 1e6:.0f} MB")
