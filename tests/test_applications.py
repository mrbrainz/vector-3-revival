"""The card in Settings that puts Vector 3.app in Applications (B123). Here always in a temporary
folder: see applications() in conftest.py."""
import plistlib
import sys
import time
from pathlib import Path

import pytest
from app_helpers import go, heat, run_until

from vector3 import places
from vector3.panels import applications as A

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="only for a Mac")


@pytest.fixture(autouse=True)
def opened_from_the_project(monkeypatch, tmp_path, request):
    """As with "Open Vector 3.command", also where the tests themselves run in a git worktree."""
    monkeypatch.delenv("VECTOR3_APP", raising=False)
    (tmp_path / "project").mkdir()
    monkeypatch.setattr(A, "ROOT", tmp_path / "project")


@pytest.fixture
def card(window):
    go(window, places.SETTINGS)
    assert window.applications.isVisible()
    return window.applications


def press(card):
    card.button.click()
    assert card.said.text() == A.BUSY and not card.button.isEnabled()
    run_until(lambda: not card._busy, 60)


def test_it_never_goes_near_the_real_folder(applications):
    assert A.FOLDER == applications and Path.home() not in applications.parents


def test_it_puts_the_app_there_and_shows_it(card, applications, monkeypatch):
    shown = []
    monkeypatch.setattr(A, "show_in_finder", shown.append)
    assert card.what.text() == A.WHAT_IT_DOES and not card.said.isVisible()
    assert not card.show_it.isVisible()
    press(card)
    about = plistlib.loads((applications / "Vector 3.app" / "Contents" / "Info.plist").read_bytes())
    assert about["CFBundleName"] == "Vector 3"
    assert card.said.text() == A.WORDS[A.DONE] and not card.button.isVisible()
    card.show_it.click()
    assert shown == [applications / "Vector 3.app"] and shown[0].is_dir()
    start = (applications / "Vector 3.app" / "Contents" / "MacOS" / "start").read_text()
    assert str(A.MAKER.parents[1]) in start and [each.name for each in applications.iterdir()] == ["Vector 3.app"]


def test_another_vector_3_is_left_alone(card, applications):
    other = applications / "Vector 3.app" / "Contents" / "Info.plist"
    other.parent.mkdir(parents=True)
    other.write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.somebody.else"}))
    before = other.read_bytes()
    press(card)
    assert card.said.text() == A.WORDS[A.ANOTHER] and card.button.isEnabled() and not card.show_it.isVisible()
    assert other.read_bytes() == before and len(list(applications.rglob("*"))) == 3


@pytest.mark.parametrize("why", ["locked", "no python", "too slow"])
def test_what_goes_wrong_is_said_and_it_can_be_tried_again(card, applications, monkeypatch, why):
    if why == "locked":
        applications.mkdir(mode=0o500)
    elif why == "no python":
        monkeypatch.setattr(A.sys, "executable", "/nowhere/python")
    else:
        monkeypatch.setattr(A, "PATIENCE", 0.01)
    press(card)
    assert card.said.text() == A.WORDS[A.FAILED] and card.button.isEnabled()
    assert not (applications / "Vector 3.app").exists()


def test_the_window_never_waits_for_it(card, monkeypatch):
    monkeypatch.setattr(A, "put_there", lambda: time.sleep(1) or A.DONE)
    began = time.monotonic()
    card.button.click()
    assert time.monotonic() - began < 0.5
    card.button.click(), card._put()                    # and only one at a time
    run_until(lambda: card.said.text() == A.WORDS[A.DONE])


def test_not_during_a_job_or_with_heat_on(connected, monkeypatch):
    monkeypatch.setattr(A, "put_there", lambda: pytest.fail("it went ahead"))
    go(connected, places.SETTINGS)
    card, worker = connected.applications, connected.worker
    run_until(card.button.isEnabled)
    claim = worker.claim("The print")
    run_until(lambda: not card.button.isEnabled())
    assert card.said.text() == worker.in_the_way() and "The print is using the printer" in card.said.text()
    claim.release()
    run_until(card.button.isEnabled)
    assert not card.said.isVisible()
    heat(connected, "M140 S50")
    card._put()                                         # even before the page has heard of it
    assert card.said.text() == A.HEAT and not card.button.isEnabled() and not card._busy
    heat(connected, "M140 S0")
    run_until(card.button.isEnabled)


@pytest.mark.parametrize("how", ["by its icon", "the download", "a git worktree", "not a Mac"])
def test_only_where_it_is_of_use(request, monkeypatch, tmp_path, how):
    if how == "by its icon":
        monkeypatch.setenv("VECTOR3_APP", "/Applications/Vector 3.app/Contents/MacOS/Vector 3")
    elif how == "the download":                         # it has no tools folder
        monkeypatch.setattr(A, "MAKER", tmp_path / "tools" / "make_mac_app.py")
    elif how == "a git worktree":
        (A.ROOT / ".git").write_text("gitdir: elsewhere")
    else:
        monkeypatch.setattr(A.sys, "platform", "linux")
        assert not A.is_of_use()                        # no window: the rest of the app is only for a Mac
        return
    window = request.getfixturevalue("window")
    go(window, places.SETTINGS)
    assert window.settings.isVisible() and not window.applications.isVisible()
    window.applications._refresh()
    assert not window.applications.isVisible()
