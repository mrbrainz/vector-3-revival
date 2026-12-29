"""The "From model to print" guide: always there, never in the way, and true."""
import pytest
from app_helpers import go, run_until, where
from PySide6.QtWidgets import QApplication, QGroupBox, QLabel, QPushButton, QScrollArea

from vector3 import bed_height, places
from vector3.panels import guide as G


def text_of(panel):
    return "\n".join(label.text() for label in panel.findChildren(QLabel)).replace("​", "")


def at_guide(window):
    """The guide's top is in sight."""
    top, area = where(window, window.guide).top(), where(window, window.findChild(QScrollArea))
    return window.guide.isVisible() and area.top() <= top < area.bottom() - 100


def test_opens_without_a_printer_and_leaves_stop_in_sight(window):
    guide = window.guide
    assert not guide.is_open and guide.toggle.isEnabled()
    window.show_panel(guide)
    guide.toggle.click()
    assert guide.is_open and guide.inside.isVisibleTo(window)
    guide.toggle.click()
    assert not guide.is_open
    for button in (window.places.buttons[places.HELP], window.printing.how):
        guide.open(False)
        go(window, places.PRINT)
        QApplication.processEvents()
        window._scroll.verticalScrollBar().setValue(0)
        button.click()
        run_until(lambda: guide.is_open and at_guide(window))
    window.danger.say("The heaters may still be on.")
    QApplication.processEvents()
    whole = window.centralWidget().rect()
    for outside in (window.stop, window.danger):
        assert outside.isVisible() and whole.contains(where(window, outside))
        assert not where(window, outside).intersects(where(window, window._scroll))
    assert window.stop.isEnabled() and QApplication.activeModalWidget() is None


def test_opens_while_a_job_has_the_printer(connected, monkeypatch, tmp_path):
    profile = tmp_path / "profile.ini"
    profile.write_text("")
    monkeypatch.setattr(bed_height, "PROFILE", profile)
    monkeypatch.setattr(bed_height, "is_measured", lambda: True)
    claim = connected.worker.claim("The print")
    try:
        run_until(lambda: not connected.printing.choose.isEnabled())
        assert connected.printing.how.isEnabled()
        go(connected, places.HELP)
        run_until(lambda: connected.guide.is_open and at_guide(connected))
        assert connected.guide.toggle.isEnabled() and connected.guide.copy.isEnabled()
    finally:
        claim.release()


@pytest.mark.parametrize("width", [1, 660, 1000])
def test_nothing_is_cut_off(window, monkeypatch, tmp_path, width):
    long = tmp_path / "Library" / "Application Support" / ("a_long_folder_name/" * 6) / "profile.ini"
    long.parent.mkdir(parents=True)
    long.write_text("")
    monkeypatch.setattr(bed_height, "PROFILE", long)
    monkeypatch.setattr(bed_height, "is_measured", lambda: True)
    window.resize(width, 700)
    window.show_guide()
    for _ in range(5):
        QApplication.processEvents()
    assert window._scroll.horizontalScrollBar().maximum() == 0
    for label in window.guide.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width()), label.text()


def test_the_profile_is_the_one_the_app_uses(window, monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(G, "show_in_finder", shown.append)
    profile = tmp_path / "moved.ini"
    monkeypatch.setattr(bed_height, "PROFILE", profile)
    guide = window.guide
    guide.open()
    assert guide.place.text() == G.MISSING
    assert not guide.copy.isEnabled() and not guide.find.isEnabled()
    profile.write_text("")
    window.worker.busy_changed.emit("")
    assert guide.place.text() == G.MISSING      # left by another printer: not this one's
    monkeypatch.setattr(bed_height, "is_measured", lambda: True)
    window.worker.busy_changed.emit("")         # as after saving a paper test
    assert str(profile) in text_of(guide)
    guide.copy.click()
    assert QApplication.clipboard().text() == str(profile)
    guide.find.click()
    assert shown == [profile]


def test_finder_only_points_at_the_file(monkeypatch):
    asked = []
    monkeypatch.setattr(G.QProcess, "startDetached", lambda *call: asked.append(call))
    G.show_in_finder("/a b/profile.ini")
    assert asked == [("/usr/bin/open", ["-R", "/a b/profile.ini"])]


def test_uses_the_names_and_sizes_the_app_has(window):
    text = text_of(window.guide)
    titles = {box.title() for box in window.findChildren(QGroupBox)}
    for title in ("Filament", "Paper test", "First-time setup"):
        assert title in titles and title in text
    buttons = {button.text() for button in window.findChildren(QPushButton)}
    for name in (*set(places.PLACES) - {places.HELP}, "Load filament", "Print", "STOP", "Copy its location", window.paper_test.higher.text(),
                 window.paper_test.lower.text()):
        assert name in buttons and name in text
    profile = bed_height.TEMPLATE.read_text()
    limits = window.worker.limits
    # The glass starts 5 mm behind Y0; the slicer bed ends where the head can reach.
    assert f"0x5,{limits.x_max:g}x5,{limits.x_max:g}x{limits.y_max:g},0x{limits.y_max:g}" in profile
    assert "max_print_height = 120\n" in profile and "no more than 120 mm high" in text
    assert "{" not in text
