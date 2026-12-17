"""Mac notifications. The sender is always a fake one here."""
import subprocess
import threading

import pytest

from vector3 import notify

tell = notify.tell          # conftest.py replaces it for every test


@pytest.fixture
def ran(monkeypatch):
    """As on a Mac with a screen, but nothing is started."""
    monkeypatch.delenv("QT_QPA_PLATFORM")
    monkeypatch.setattr(notify.sys, "platform", "darwin")
    calls = []
    monkeypatch.setattr(notify.subprocess, "run", lambda command, **how: calls.append((command, how)))
    return calls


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
