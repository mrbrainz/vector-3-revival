"""Mac notifications. The sender is always a fake one here."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from vector3 import notify

tell = notify.tell          # conftest.py replaces it for every test


@pytest.fixture
def ran(monkeypatch):
    """As on a Mac with a screen, but nothing is started."""
    monkeypatch.delenv("QT_QPA_PLATFORM")
    monkeypatch.delenv("VECTOR3_APP", raising=False)
    monkeypatch.setattr(notify.sys, "platform", "darwin")
    calls = Calls()

    def run(command, **how):
        calls.append((command, how))
        return subprocess.CompletedProcess(command, calls.codes.pop(0) if calls.codes else 0)
    monkeypatch.setattr(notify.subprocess, "run", run)
    return calls


class Calls(list):
    """What was run. `codes` are the exit codes to give, 0 when there are no more."""

    def __init__(self):
        super().__init__()
        self.codes = []


def finish():
    for thread in threading.enumerate():
        if thread.name == "notification":
            thread.join(5)


def test_a_file_name_is_never_part_of_the_command(ran):
    nasty = '" & (do shell script "touch /tmp/x") & " $(id) `id` -e \\'
    tell("The print is finished", nasty)
    finish()
    [(command, how)] = ran
    assert command == [*notify.COMMAND, "The print is finished", nasty]
    assert nasty not in " ".join(notify.COMMAND) and not how.get("shell") and how["timeout"]


@pytest.mark.parametrize("problem", [FileNotFoundError(), PermissionError(), ValueError("null byte"),
                                     subprocess.TimeoutExpired("osascript", 15)])
def test_failing_to_send_is_harmless(ran, monkeypatch, problem):
    def fail(*_, **__):
        raise problem
    monkeypatch.setattr(notify.subprocess, "run", fail)
    crashes = []
    monkeypatch.setattr(threading, "excepthook", crashes.append)
    tell("a", "b")
    finish()
    assert not crashes


def test_no_thread_to_be_had(ran, monkeypatch):
    def fail(_):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(threading.Thread, "start", fail)
    tell("a", "b")


def test_a_slow_mac_is_not_waited_for(ran, monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(notify.subprocess, "run", lambda *_, **__: gate.wait(10))
    tell("a", "b")
    assert any(each.name == "notification" for each in threading.enumerate())
    gate.set()
    finish()


def test_nothing_is_sent_without_a_screen(ran, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    tell("a", "b")
    finish()
    assert not ran


def test_names_are_made_fit_to_show():
    assert notify.plain("a\nb\0c‮gcode.exe \ud800") == "a b c gcode.exe"
    assert len(notify.plain("x" * 300)) == notify.LONGEST and notify.plain("Böat ✓.gcode") == "Böat ✓.gcode"


# ---- opened as today, or from Vector 3.app ----------------------------------------
APP = "/somewhere/Vector 3.app/Contents/MacOS/Vector 3"


def test_opened_as_today_it_is_sent_exactly_as_before(ran):
    tell("The print is finished", "cube.gcode")
    finish()
    nothing = subprocess.DEVNULL
    assert ran == [(["/usr/bin/osascript", "-e", "on run argv", "-e",
                     "display notification (item 2 of argv) with title (item 1 of argv)", "-e",
                     "end run", "--", "The print is finished", "cube.gcode"],
                    {"stdin": nothing, "stdout": nothing, "stderr": nothing, "timeout": 15})]


@pytest.mark.parametrize("code", [1, -9])
def test_opened_as_today_a_failure_is_not_tried_again(ran, code):
    ran.codes = [code]
    tell("a", "b")
    finish()
    assert len(ran) == 1


def test_opened_from_vector_3_app_the_helper_in_it_sends_it(ran, monkeypatch):
    monkeypatch.setenv("VECTOR3_APP", APP)
    tell("The print is finished", '" & $(id)')
    finish()
    [(command, how)] = ran                          # and not a second time by osascript
    assert command == [APP, str(notify.HELPER), "send", "The print is finished", '" & $(id)']
    assert notify.HELPER.is_file() and how["timeout"] and not how.get("shell")
    assert how["env"] == {**os.environ, "__PYVENV_LAUNCHER__": sys.executable}


@pytest.mark.parametrize("code", [1, 3, -6, -9],
                         ids=["failed", "not asked yet", "crashed", "killed"])
def test_if_the_helper_cannot_send_it_osascript_does(ran, monkeypatch, code):
    monkeypatch.setenv("VECTOR3_APP", APP)
    ran.codes = [code]
    tell("a", "b")
    finish()
    assert [command[0] for command, _ in ran] == [APP, "/usr/bin/osascript"]
    assert ran[1][0] == [*notify.COMMAND, "a", "b"] and "env" not in ran[1][1]


# Real programs from here, but only ones written by the test. Nothing reaches the Mac.
@pytest.fixture
def programs(tmp_path, monkeypatch):
    """Give the helper's script. Returns the file in which "osascript" writes what it was told."""
    said = tmp_path / "said"

    def script(name, text):
        file = tmp_path / name
        file.write_text(f"#!/bin/zsh\n{text}\n")
        file.chmod(0o755)
        return str(file)

    def use(helper):
        monkeypatch.delenv("QT_QPA_PLATFORM")
        osascript = script("osascript", f'print -rn -- "$@" > {said}')
        monkeypatch.setattr(notify, "COMMAND", (osascript,))
        monkeypatch.setenv("VECTOR3_APP", script("helper", helper))
        return said
    return use


@pytest.mark.parametrize("helper", ["kill -ABRT $$", "kill -KILL $$", "exit 1"])
def test_a_helper_that_crashes_costs_nothing(programs, helper):
    said = programs(helper)
    began = time.monotonic()
    tell("Failed", "cube")
    assert time.monotonic() - began < 0.5
    finish()
    assert said.read_text() == "Failed cube"


def test_a_helper_that_is_not_there_costs_nothing(programs, monkeypatch):
    said = programs("exit 0")
    monkeypatch.setenv("VECTOR3_APP", "/not/there")
    tell("Failed", "cube")
    finish()
    assert said.read_text() == "Failed cube"


def test_a_helper_that_hangs_is_not_waited_for_and_then_stopped(programs, monkeypatch):
    said = programs("exec sleep 30")
    monkeypatch.setattr(notify, "SECONDS", 1)
    began = time.monotonic()
    tell("Failed", "cube")
    tell("Failed", "cube")
    assert time.monotonic() - began < 0.5 and not said.exists()
    finish()
    assert time.monotonic() - began < 5 and said.read_text() == "Failed cube"


def test_the_app_can_close_while_a_helper_hangs(programs):
    programs("exec sleep 3")
    code = "from vector3 import notify; notify.COMMAND = ('/usr/bin/true',); notify.tell('a', 'b')"
    began = time.monotonic()
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1], check=True,
                   timeout=20)
    assert time.monotonic() - began < 2
