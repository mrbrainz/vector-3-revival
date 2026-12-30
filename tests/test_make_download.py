"""The Mac download: tools/make_download.py. The whole of it is only made here if its parts are there:

    VECTOR3_DOWNLOAD_PARTS=FOLDER/parts .venv/bin/python tools/test.py tests/test_make_download.py
"""
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from test_safety import APP, SPEED, guard_finished, is_off, wait_for

from vector3.fake_printer import FakePort

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_download as M  # noqa: E402

PARTS = os.environ.get("VECTOR3_DOWNLOAD_PARTS")
# What the packed app may not see, as another Mac has none of it.
CLOSED = "(version 1)(allow default)" + "".join(f'(deny file-read* (subpath "{each}"))' for each in (
    "/opt/homebrew", "/usr/local", ROOT, Path(sys.prefix)))


def test_a_part_with_another_sum_is_never_used(tmp_path):
    (tmp_path / "a.whl").write_bytes(b"right")
    right = hashlib.sha256(b"right").hexdigest()
    assert M.part("a==1", "a.whl", right, tmp_path).name == "a.whl"
    (tmp_path / "a.whl").write_bytes(b"wrong")
    with pytest.raises(SystemExit, match="not the file"):
        M.part("a==1", "a.whl", right, tmp_path)


def test_every_part_has_its_licence():
    folder = ROOT / "tools" / "licences"
    there = {each.name.split(" (")[0] for each in folder.iterdir()}
    assert {"pyserial", "pyobjc-core", "PySide6 and Qt"} <= there      # Python and Printrun bring their own
    there = {each.stem for each in (folder / "Built into Python").iterdir()}
    assert {"openssl-3", "sqlite", "expat", "libffi", "liblzma", "bzip2", "mpdecimal", "libuuid", "hacl-star"} <= there


def test_every_piece_that_qt_names_has_its_licence():
    folder = ROOT / "tools" / "licences" / "Built into Qt"
    named = sorted(folder.glob("*/qt_attribution.json.txt"))
    assert len(named) > 25
    for path in named:
        pieces = json.loads(path.read_text(encoding="utf-8"), strict=False)
        for piece in pieces if isinstance(pieces, list) else [pieces]:
            own = piece.get("LicenseFile") or piece.get("LicenseFiles") or []
            own = [Path(each).name.removesuffix(".txt") + ".txt" for each in ([own] if isinstance(own, str) else own)]
            if own:
                assert all(list(folder.glob(f"*/{each}")) for each in own), (path, own)
            else:
                assert (folder / "Texts by name" / f"{piece['LicenseId']}.txt").is_file(), piece["Name"]


def test_the_parts_are_the_versions_that_the_app_is_tested_with():
    wanted = {line.lower() for line in (ROOT / "requirements.txt").read_text().split() if "pytest" not in line}
    for _, _, own in M.CHIPS.values():
        named = {each[0].lower() for each in (*own, *M.FOR_BOTH)}
        assert wanted <= named, wanted - named


def test_an_image_that_the_mac_keeps_open_is_let_go(tmp_path, monkeypatch):
    kept, asked = [["/dev/disk98"], ["/dev/disk98"], []], []
    monkeypatch.setattr(M, "run", lambda *words, **more: asked.append(words[1]))
    monkeypatch.setattr(M, "opened", lambda image: kept.pop(0))
    monkeypatch.setattr(M.subprocess, "run", lambda words, **more: asked.append(words[1:]))
    monkeypatch.setattr(M.time, "sleep", lambda seconds: None)
    M.pack(tmp_path, tmp_path / "new.dmg")
    assert asked == ["create", ["detach", "-quiet", "/dev/disk98"], ["detach", "-quiet", "/dev/disk98"], "verify"]


@pytest.fixture
def shell(tmp_path):
    """Vector 3.app with the real start.sh, and a program that only says how it was started."""
    app = tmp_path / "Somewhere" / "Vector 3.app"
    inside = app / "Contents"
    for each in "MacOS", "Resources/app", "Resources/python":
        (inside / each).mkdir(parents=True)
    (inside / "Resources" / "start.sh").write_text(M.START)
    (inside / "MacOS" / "Vector 3").write_text('#!/bin/zsh\nprint -r -- "$@" "in $PWD" "$PYTHONHOME" "$PYTHONPATH."\n')
    (inside / "MacOS" / "Vector 3").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()

    def start(**more):
        return subprocess.run(["/bin/zsh", "-f", inside / "Resources" / "start.sh"], capture_output=True, text=True,
                              env={"HOME": str(home), "PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path),
                                   "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": "/somewhere/else", **more})
    return app, home, start


def test_start_uses_only_what_is_inside_and_logs_at_the_persons_own(shell):
    app, home, start = shell
    assert start().returncode == 0
    said = (home / "Library" / "Logs" / "Vector 3" / "app.log").read_text()
    resources = app / "Contents" / "Resources"
    assert said == f"-m vector3.app in {resources / 'app'} {resources / 'python'} .\n"


def test_start_refuses_in_the_disk_image_and_without_a_place_for_the_log(shell):
    app, home, start = shell
    (app.parent / "Applications").symlink_to("/Applications")
    done = start()
    assert done.returncode == 1 and "drag Vector 3 to your Applications" in done.stderr
    assert not (home / "Library").exists()
    (app.parent / "Applications").unlink()
    (home / "Library").write_text("in the way")
    done = start()
    assert done.returncode == 1 and "no place to write down" in done.stderr


def test_a_missing_part_is_told_only_once(shell, tmp_path):
    app, home, start = shell
    (app / "Contents" / "Resources" / "app").rmdir()
    told, pretend = tmp_path / "told", tmp_path / "bin"
    pretend.mkdir()
    (pretend / "osascript").write_text(f'#!/bin/zsh\nprint -r -- "${{@[-1]}}" >> "{told}"\n')
    (pretend / "osascript").chmod(0o755)
    done = start(PATH=f"{pretend}:/usr/bin:/bin", QT_QPA_PLATFORM="")
    assert done.returncode == 1
    time.sleep(1.5)         # the one that watches looks every 0.3 s
    assert told.read_text() == "A part of the app is missing. Download it again, and drag the new one to your Applications folder.\n"


def test_the_logs_of_the_project_folder_stay_where_they_are():
    code = "from vector3 import app; print(app.LOGS)"
    for env, logs in ({}, ROOT / "logs"), ({"VECTOR3_LOGS": "/a/b"}, "/a/b"):
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, **env},
                              capture_output=True, text=True)
        assert done.stdout.strip() == str(logs), done.stderr


# ---- all of it --------------------------------------------------------------------
@pytest.mark.skipif(not PARTS, reason="Its parts are not here: see the top of this file.")
@pytest.mark.parametrize("chip", list(M.CHIPS))
def test_the_download(chip, tmp_path):
    """One test for each kind of Mac, as making it is most of the work."""
    app = dragged_out(chip, tmp_path)
    (tmp_path / "home").mkdir()
    opens_and_closes_with_nothing_else_on_the_mac(app / "Contents", tmp_path / "home")
    for how in signal.SIGKILL, signal.SIGSTOP:
        with FakePort(speed=SPEED) as port:
            its_crash_guard_turns_the_heat_off(app / "Contents", port, tmp_path / "home", how)
    M.run("codesign", "--verify", "--deep", "--strict", app)        # so nothing was written inside
    packed = {each.name for each in (app / "Contents" / "Resources" / "licences").rglob("*")}
    named = [each for each in (ROOT / "tools" / "licences").rglob("*") if each.is_file() and each.name[0] != "."]
    assert all(each.suffix.lower() == ".txt" for each in named)         # they open by a double-click
    assert {each.name for each in named} < packed
    own = app / "Contents" / "Resources" / "licences" / "Vector 3 (GPL 3 or later).txt"
    assert own.read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert own.read_text().split()[:7] == "GNU GENERAL PUBLIC LICENSE Version 3, 29".split()


def dragged_out(chip, folder):
    """Vector 3.app, as somebody has it who dragged it out of the disk image."""
    (folder / "parts").symlink_to(Path(PARTS).resolve())
    image, mount = M.make(folder, chip), folder / "mount"
    mount.mkdir()
    M.run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
    try:
        assert sorted(each.name for each in mount.iterdir() if each.name[0] != ".") == ["Applications", "Vector 3.app"]
        subprocess.run(["ditto", mount / "Vector 3.app", folder / "Vector 3.app"], check=True)
    finally:
        subprocess.run(["hdiutil", "detach", "-quiet", mount], check=True)
    return folder / "Vector 3.app"


def bare(home, **more):
    return {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": tempfile.gettempdir(),
            "QT_QPA_PLATFORM": "offscreen", **more}


def opens_and_closes_with_nothing_else_on_the_mac(packed, tmp_path):
    app = subprocess.Popen(["/usr/bin/sandbox-exec", "-p", CLOSED, packed / "MacOS" / "start"],
                           env=bare(tmp_path, VECTOR3_SETTINGS=str(tmp_path / "settings")))
    try:
        settings = tmp_path / "Library" / "Application Support" / "Vector 3"
        wait_for(lambda: (settings / "app.lock").exists(), 40)
        time.sleep(3)
        assert app.poll() is None
        app.send_signal(signal.SIGTERM)
        assert app.wait(20) == 0
    finally:
        app.kill()
    log = (tmp_path / "Library" / "Logs" / "Vector 3" / "app.log").read_text()
    assert "Traceback" not in log and "Error" not in log, log


def its_crash_guard_turns_the_heat_off(packed, port, tmp_path, how):
    """No VECTOR3_SETTINGS here: the settings of an earlier user are where they were."""
    where = """from vector3 import chosen, safety
from vector3.panels import applications
import sys
print(chosen.SETTINGS, sys.executable, safety.GUARD, applications.is_of_use(), sep="|", flush=True)
"""
    program = packed / "MacOS" / "Vector 3"
    app = subprocess.Popen(
        ["/usr/bin/sandbox-exec", "-p", CLOSED, program, "-c", where + APP, port.path, str(tmp_path), "hot"],
        cwd=packed / "Resources" / "app", text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=bare(tmp_path, PYTHONHOME=str(packed / "Resources" / "python"), PYTHONDONTWRITEBYTECODE="1"))
    try:
        settings, python, guard, offers_an_app = app.stdout.readline().strip().split("|")
        assert settings == str(tmp_path / "Library" / "Application Support" / "Vector 3")
        assert offers_an_app == "False"         # to put Vector 3.app in Applications: it is there
        assert Path(python).samefile(program) and Path(guard).is_relative_to(packed)
        assert app.stdout.readline() == "READY\n" and port.printer.nozzle.target == 190
        os.kill(app.pid, how)
        wait_for(lambda: is_off(port))
        wait_for(lambda: guard_finished(port))      # before the port goes away
        app.kill()
        app.wait(20)
    finally:
        app.kill()
