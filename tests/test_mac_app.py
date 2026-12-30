"""Vector 3.app: it opens the app in this project, as Vector 3, and says so if it cannot.

It is run here without the Mac's "open", so no window or question ever shows.
"""
import json
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_safety import guard_finished, is_off, port, wait_for  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_mac_app as M  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="only for a Mac")

# Stands in for the real app, and tells what it was started as.
TELLS = """
import json, os, sys
os.unlink(os.environ["VECTOR3_OPENING"])        # as the real one does once its window is there
from Foundation import NSBundle
print(json.dumps([os.getpid(), NSBundle.mainBundle().bundleIdentifier(), sys.executable, sys.prefix,
                  os.getcwd(), sys.argv[1:], os.environ.get("VECTOR3_APP")]), flush=True)
"""
# The same, but it connects to the pretend printer of the test, heats it and waits.
HEATS = """
import os, time
os.unlink(os.environ["VECTOR3_OPENING"])
from vector3 import pretend
port = os.environ["TEST_PORT"]
pretend.add(port, os.readlink(port))        # as if this app had started it: see ports.is_real()
from vector3.gate import Gate
from vector3.link import PrinterLink
from vector3.safety import Supervisor
link = PrinterLink(log_dir="logs", start_timeout=5, quiet=0.1, gate=Gate())
link.gate.choose_material("PLA")
s = Supervisor(port, link, poll=0.1,
               guard_args=("--quiet", "--patience", "1.5"))
s.connect()
link.ask("M104 S190"); link.ask("M140 S50")
print("READY", flush=True)
time.sleep(60)
"""


@pytest.fixture
def project(tmp_path):
    """A project folder with an awkward name. Its app.py is the test's, the rest the real one."""
    folder = tmp_path / "Bob's $HOME project"
    (folder / "vector3").mkdir(parents=True)
    (folder / "vector3" / "__init__.py").write_text(f"__path__.append({str(ROOT / 'vector3')!r})")
    (folder / "vector3" / "app.py").write_text(TELLS)
    return folder


@pytest.fixture
def opened(tmp_path):
    """Open it as the Mac does. Any question it would show is written down instead."""
    tools, asked = tmp_path / "tools", tmp_path / "asked"
    tools.mkdir()
    (tools / "osascript").write_text(f'#!/bin/zsh\nprint -rn -- "${{@[-1]}}" > {asked}\n')
    (tools / "osascript").chmod(0o755)

    def run(app, *words, **more):
        env = {**os.environ, "PATH": f"{tools}:/usr/bin:/bin:/usr/sbin:/sbin", **more}
        for name in "LANG", "LC_ALL", "PYTHONPATH":
            env.pop(name, None)                 # an app opened from the Dock has none of these
        asked.unlink(missing_ok=True)
        done = subprocess.run([app / "Contents" / "MacOS" / "start", *words], env=env, cwd="/",
                              capture_output=True, text=True, timeout=30)
        return done.returncode, asked.read_text() if asked.exists() else ""
    return run


def told(project):
    return json.loads((project / "logs" / "app.log").read_text().splitlines()[-1])


def signed(app):
    return subprocess.run(["codesign", "--verify", "--strict", app],
                          capture_output=True).returncode == 0


def test_it_runs_the_projects_app_as_vector_3_with_the_usual_python(tmp_path, project, opened):
    app = M.make(tmp_path / "somewhere else", project)
    assert app == tmp_path / "somewhere else" / "Vector 3.app" and signed(app)
    assert opened(app) == (0, "")
    _, name, python, prefix, folder, words, itself = told(project)
    assert name == M.IDENTIFIER
    # The crash guard is started with sys.executable, so it must be the usual one.
    assert (python, prefix) == (sys.executable, sys.prefix)
    assert Path(folder) == project and words == []
    assert itself == str(app / "Contents" / "MacOS" / "Vector 3")


def test_what_the_mac_reads_about_it(tmp_path, project):
    app = M.make(tmp_path, project)
    about = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert about["CFBundleName"] == "Vector 3" and about["LSAppNapIsDisabled"] is True
    assert os.access(app / "Contents" / "MacOS" / about["CFBundleExecutable"], os.X_OK)
    icon = app / "Contents" / "Resources" / f"{about['CFBundleIconFile']}.icns"
    assert icon.read_bytes()[:4] == b"icns" and icon.stat().st_size > 5000
    assert [each.name for each in tmp_path.glob(".vector3-*")] == []


def test_a_second_copy_of_the_project_makes_one_the_mac_tells_apart(tmp_path, project):
    (project / ".git").write_text("gitdir: elsewhere")
    app = M.make(tmp_path, project)
    about = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert about["CFBundleIdentifier"] == M.TRIAL != M.IDENTIFIER


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGSTOP])
def test_killed_or_frozen_while_hot_the_crash_guard_turns_the_heat_off(tmp_path, project,
                                                                      port, how):  # noqa: F811
    (project / "vector3" / "app.py").write_text(HEATS)
    app = M.make(tmp_path, project)
    env = {**os.environ, "TEST_PORT": port.path}
    running = subprocess.Popen([app / "Contents" / "MacOS" / "start"], env=env, cwd="/")
    log = project / "logs" / "app.log"
    try:
        wait_for(lambda: log.exists() and "READY" in log.read_text())
        assert port.printer.nozzle.target == 190
        started = subprocess.run(["ps", "-o", "command=", "-p", str(running.pid)],
                                 capture_output=True, text=True).stdout
        assert started.strip().endswith("Vector 3.app/Contents/MacOS/Vector 3 -m vector3.app")
        os.kill(running.pid, how)
        wait_for(lambda: is_off(port))
        running.wait(20)
        wait_for(lambda: guard_finished(port))
    finally:
        running.kill()
        running.wait()


def test_the_mac_is_asked_about_notifications_by_a_program_of_its_own(tmp_path, project, opened):
    asked = tmp_path / "helper"
    (project / "vector3" / "mac_notify.py").write_text(f"""
import os, sys
from Foundation import NSBundle
name = NSBundle.mainBundle().bundleIdentifier()
open({str(asked)!r}, "w").write(f"{{os.getpid()}} {{name}} {{sys.argv[1:]}}")
""")
    assert opened(M.make(tmp_path, project)) == (0, "")
    wait_for(lambda: asked.exists() and asked.read_text())
    helper, _, rest = asked.read_text().partition(" ")
    assert rest == f"{M.IDENTIFIER} ['ask']" and int(helper) != told(project)[0]


def test_a_notification_from_the_app_is_sent_as_vector_3(tmp_path, project, opened):
    """The whole way, up to a stand-in for the helper: the Mac itself is never reached."""
    helper, sent = tmp_path / "stand_in.py", tmp_path / "sent"
    helper.write_text(f"""
import sys
from Foundation import NSBundle
open({str(sent)!r}, "w").write(f"{{NSBundle.mainBundle().bundleIdentifier()}} {{sys.argv[1:]}}")
""")
    (project / "vector3" / "app.py").write_text(f"""
import os
from pathlib import Path
from vector3 import notify
os.unlink(os.environ["VECTOR3_OPENING"])
notify.HELPER, notify.COMMAND = Path({str(helper)!r}), ("/usr/bin/false",)
notify._send("The print is finished", "cube.gcode")
""")
    assert opened(M.make(tmp_path, project)) == (0, "")
    assert sent.read_text() == f"{M.IDENTIFIER} ['send', 'The print is finished', 'cube.gcode']"


# ---- when something is missing -------------------------------------------------------
def test_no_python_is_said_plainly(tmp_path, project, opened):
    app = M.make(tmp_path, project, pythons=("/no/python3.12",))
    script = app / "Contents" / "MacOS" / "start"
    script.write_text(script.read_text().replace(sys.executable, "/no/python"))
    code, asked = opened(app)
    assert code == 1 and asked.startswith("Python 3.12 is missing. Install it from python.org.")
    assert "Open Vector 3.command" in asked and str(project) in asked
    assert not (project / "logs").exists()


def test_not_set_up_yet_is_said_plainly(tmp_path, project, opened):
    app = M.make(tmp_path, project, pythons=(sys.executable,))
    script = app / "Contents" / "MacOS" / "start"
    script.write_text(script.read_text().replace(f"python={sys.executable}",
                                                 "python=/usr/bin/false"))
    code, asked = opened(app)
    assert code == 1 and asked.startswith("It is not set up yet.") and str(project) in asked


def test_a_project_that_has_moved_is_said_plainly(tmp_path, project, opened):
    app = M.make(tmp_path, project)
    project.rename(tmp_path / "moved")
    code, asked = opened(app)
    assert code == 1 and asked.startswith("Its folder is not where it was")
    assert str(project) in asked


def test_after_python_was_updated_it_takes_the_new_starter(tmp_path, project, opened):
    app = M.make(tmp_path, project)
    starter = app / "Contents" / "Resources" / "python_starter"
    right = starter.read_bytes()
    starter.write_bytes(b"from an older Python")
    (app / "Contents" / "MacOS" / "Vector 3").write_bytes(b"that no longer runs")
    assert opened(app) == (0, "")
    assert told(project)[1] == M.IDENTIFIER and starter.read_bytes() == right and signed(app)


def test_if_it_cannot_take_the_new_starter_it_still_opens(tmp_path, project, opened):
    app = M.make(tmp_path, project)
    (app / "Contents" / "Resources" / "python_starter").write_bytes(b"from an older Python")
    (app / "Contents" / "MacOS" / "Vector 3").write_bytes(b"that no longer runs")
    (app / "Contents" / "MacOS").chmod(0o500)
    try:
        assert opened(app) == (0, "")
        assert told(project)[2] == sys.executable
    finally:
        (app / "Contents" / "MacOS").chmod(0o700)


AGAIN = "Try once more. If it happens again, the reason is at the end of the file app.log."


def message(tmp_path):
    asked = tmp_path / "asked"
    wait_for(lambda: asked.exists() and asked.read_text())
    return asked.read_text()


@pytest.mark.parametrize("in_the_way", ["a file", "a locked folder", "a locked log"])
def test_no_place_for_the_log_is_said_plainly(tmp_path, project, opened, in_the_way):
    app, logs = M.make(tmp_path, project), project / "logs"
    if in_the_way == "a file":
        logs.write_text("")
    else:
        logs.mkdir()
        (logs / "app.log").write_text("")
        locked = logs if in_the_way == "a locked folder" else logs / "app.log"
        if locked is logs:
            (logs / "app.log").unlink()
        locked.chmod(0o400)
    try:
        code, asked = opened(app)
    finally:
        logs.chmod(0o700)
    assert code == 1 and asked.startswith("It has no place to write down what it does")
    assert str(logs) in asked


@pytest.mark.parametrize("ending", ["import not_there", "raise RuntimeError('oh')", "import os; os.abort()",
                                    "import os; os.kill(os.getpid(), 9)", "raise SystemExit(1)", "x = = 1"])
def test_an_app_that_stops_before_its_window_is_there_says_so(tmp_path, project, opened, ending):
    (project / "vector3" / "app.py").write_text(ending)
    opened(M.make(tmp_path, project))
    asked = message(tmp_path)
    assert asked == AGAIN


@pytest.mark.parametrize("pressed", ["Show the file in Finder", "OK"])
def test_the_button_shows_the_log_in_finder(tmp_path, project, opened, pressed):
    """Stand-ins for the alert and for Finder."""
    tools, shown, words = tmp_path / "tools", tmp_path / "shown", tmp_path / "words"
    (tools / "osascript").write_text(f'#!/bin/zsh\nprint -r -- "$@" > {words}\nprint {pressed}\n')
    (tools / "open").write_text(f'#!/bin/zsh\nprint -rn -- "$1|$2" > {shown}\n')
    (tools / "open").chmod(0o755)
    (project / "vector3" / "app.py").write_text("x = = 1")
    opened(M.make(tmp_path, project))
    wait_for(lambda: words.exists() and AGAIN in words.read_text())
    assert '"Vector 3 could not open"' in words.read_text() and f'"{pressed}"' in words.read_text()
    if pressed == "OK":
        time.sleep(0.5)
        assert not shown.exists()
    else:
        wait_for(lambda: shown.exists() and shown.read_text())
        assert shown.read_text() == f"-R|{project / 'logs' / 'app.log'}"


@pytest.mark.parametrize("broken", ["", "window", "height", "second copy"])
def test_the_real_app_tells_whether_it_has_opened(tmp_path, project, opened, broken):
    """The real app.py, with a stand-in for the window. Its home folder is the test's."""
    changes = {
        "": "",
        "window": "app.MainWindow = lambda worker: 1 / 0",
        "height": "app.bed_height.adopt_old = height",
        "second copy": "app.only_copy = lambda path: None"}[broken]
    (project / "vector3" / "app.py").write_text(f"""
import importlib.util, os, sys
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
spec = importlib.util.spec_from_file_location("vector3.the_app", {str(ROOT / "vector3" / "app.py")!r})
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
waiting = Path(os.environ["VECTOR3_OPENING"])
assert waiting.exists()
def height():
    raise app.HeightProblem("unreadable")
class Box:
    warning = critical = staticmethod(lambda *words: print("SAID", words[2], flush=True))
app.QMessageBox = Box
{changes}
qt = QApplication(["test"])
QTimer.singleShot(1500, lambda: (print("OPEN", not waiting.exists(), flush=True), qt.quit()))
sys.exit(app.main())
""")
    home = tmp_path / "home"
    home.mkdir()
    code, _ = opened(M.make(tmp_path, project), HOME=str(home), VECTOR3_SETTINGS=str(tmp_path / "settings"))
    log = (project / "logs" / "app.log").read_text()
    if broken == "window":
        assert message(tmp_path) == AGAIN
        assert "ZeroDivisionError" in log
        return
    time.sleep(1)                                       # longer than it takes to notice
    assert not (tmp_path / "asked").exists(), log
    assert ("OPEN True" in log and code == 0) if not broken else ("SAID" in log and code == 1), log


def test_making_it_never_shows_an_alert(tmp_path, project, monkeypatch):
    """Nobody is opening it then. A stand-in would write down that it was asked for."""
    tools, asked = tmp_path / "bin", tmp_path / "asked"
    tools.mkdir()
    (tools / "osascript").write_text(f'#!/bin/zsh\nprint -rn -- "$@" > {asked}\n')
    (tools / "osascript").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tools}:{os.environ['PATH']}")
    M.make(tmp_path, project, python="/usr/bin/false")
    assert not asked.exists()


@pytest.mark.parametrize("name", ["@PYTHON@", "@PROJECT@ @PYTHONS@"])
def test_a_folder_named_like_a_blank_in_the_script(tmp_path, project, opened, name):
    moved = project.rename(tmp_path / name)
    assert opened(M.make(tmp_path / "made", moved)) == (0, "")
    assert Path(told(moved)[4]) == moved


# ---- making it ------------------------------------------------------------------------
def test_making_it_again_replaces_it(tmp_path, project, opened):
    M.make(tmp_path, project)
    app = M.make(tmp_path, project)
    assert opened(app) == (0, "") and signed(app)


def test_another_app_of_that_name_is_left_alone(tmp_path, project):
    other = tmp_path / "Vector 3.app" / "Contents"
    other.mkdir(parents=True)
    (other / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.other"}))
    with pytest.raises(SystemExit, match="left alone"):
        M.make(tmp_path, project)
    shutil.rmtree(other)                            # nor one that says nothing about itself
    with pytest.raises(SystemExit, match="left alone"):
        M.make(tmp_path, project)


def test_it_goes_nowhere_unless_told_where():
    said = subprocess.run([sys.executable, ROOT / "tools" / "make_mac_app.py"],
                          capture_output=True, text=True)
    assert said.returncode == 2 and "folder" in said.stderr
