"""The helper that sends notifications as Vector 3, with a made-up Mac: nothing is ever shown."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vector3 import mac_notify as N

ROOT = Path(__file__).resolve().parents[1]


class Mac:
    """Stands in for the Mac's notification classes, all in one."""

    def __init__(self, allowed=2, problem=None, granted=True, silent=()):
        self.allowed, self.problem, self.granted, self.silent = allowed, problem, granted, silent
        self.asked, self.sent, self.content = [], [], {}
        self.returned = []

    def __getitem__(self, name):
        return self

    def currentNotificationCenter(self):
        return self

    alloc = init = currentNotificationCenter

    def _back(self, name, back, *given):
        if name not in self.silent:
            self.returned.append(back(*given))

    def getNotificationSettingsWithCompletionHandler_(self, back):
        self._back("settings", back, self)

    def authorizationStatus(self):
        return self.allowed

    def requestAuthorizationWithOptions_completionHandler_(self, options, back):
        self.asked.append(options)
        self._back("ask", back, self.granted, None)

    def setTitle_(self, title):
        self.content["title"] = title

    def setBody_(self, body):
        self.content["body"] = body

    def requestWithIdentifier_content_trigger_(self, name, content, trigger):
        return name, dict(content.content), trigger

    def addNotificationRequest_withCompletionHandler_(self, request, back):
        self.sent.append(request)
        self._back("add", back, self.problem)


def test_it_sends_the_words_as_they_are():
    mac = Mac()
    nasty = '" & (do shell script "x") -- ü🙂\n'
    assert N.send(mac, "The print is finished", nasty) == N.SENT
    assert N.send(mac, "Again", nasty) == N.SENT
    assert [content for _, content, _ in mac.sent] == [
        {"title": "The print is finished", "body": nasty}, {"title": "Again", "body": nasty}]
    assert mac.sent[0][0] != mac.sent[1][0]         # or the second would replace the first
    assert mac.sent[0][2] is None and mac.asked == []


def test_a_no_from_the_person_is_respected():
    mac = Mac(allowed=N.DENIED)
    assert N.send(mac, "a", "b") == N.SENT and mac.sent == []


@pytest.mark.parametrize("mac", [
    Mac(allowed=N.NOT_DETERMINED), Mac(problem="no room"), Mac(silent=["settings"]),
    Mac(silent=["add"])], ids=["not asked yet", "problem", "no answer", "no answer to sending"])
def test_if_it_could_not_be_sent_it_says_so(mac):
    assert N.send(mac, "a", "b", seconds=0.05) not in (N.SENT, None)
    assert mac.asked == []                          # never the question in the middle of a print


def test_asking():
    assert N.ask(Mac()) == N.SENT
    assert N.ask(Mac(granted=False)) == N.FAILED
    assert N.ask(Mac(silent=["ask"]), seconds=0.05) == N.FAILED


def test_what_the_mac_calls_back_returns_nothing():
    """Anything else ends the program: seen on 2026-12-29."""
    mac = Mac()
    N.send(mac, "a", "b")
    N.ask(mac)
    assert mac.returned == [None] * 3


@pytest.mark.skipif(sys.platform != "darwin", reason="only for a Mac")
def test_the_macs_own_classes_are_found():
    classes = N.load()
    assert all(classes.values()) and len(classes) == 3
    known = classes["UNUserNotificationCenter"].instanceMethodForSelector_
    for call in N.BLOCKS:
        assert known(call.decode())


@pytest.mark.parametrize("words", [["ask"], ["send", "a", "b"], [], ["send", "a"], ["x"]])
def test_a_test_never_reaches_the_mac(words):
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    done = subprocess.run([sys.executable, ROOT / "vector3" / "mac_notify.py", *words], env=env,
                          capture_output=True, text=True, timeout=20)
    assert (done.returncode, done.stderr) == (N.FAILED, "")


def test_the_app_itself_never_loads_it():
    for file in (ROOT / "vector3").rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        assert "import mac_notify" not in text and "mac_notify import" not in text, file
