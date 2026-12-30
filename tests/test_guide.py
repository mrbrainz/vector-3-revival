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
    assert "Close the guide" not in {each.text() for each in window.findChildren(QPushButton)}
    window.places.buttons[places.HELP].click()
    assert window.guide.inside.isVisible()              # under "What went wrong?"
    assert where(window, window.help_print).top() < where(window, window.guide).top()
    go(window, places.PRINT)
    QApplication.processEvents()
    window._scroll.verticalScrollBar().setValue(0)
    window.printing.how.click()
    run_until(lambda: at_guide(window))
    window._halt("The printer is stopped.")
    QApplication.processEvents()
    whole = window.centralWidget().rect()
    for outside in (window.stop, window.halted):
        assert outside.isVisible() and whole.contains(where(window, outside))
        assert not where(window, outside).intersects(where(window, window._scroll))
    assert window.stop.isEnabled() and QApplication.activeModalWidget() is None


def test_opens_while_a_job_has_the_printer(connected):
    claim = connected.worker.claim("The print")
    try:
        run_until(lambda: not connected.printing.choose.isEnabled())
        assert connected.printing.how.isEnabled()
        connected.show_guide()
        run_until(lambda: at_guide(connected))
    finally:
        claim.release()


@pytest.mark.parametrize("width", [1, 660, 1000])
def test_nothing_is_cut_off(window, width):
    window.resize(width, 700)
    window.show_guide()
    for _ in range(5):
        QApplication.processEvents()
    assert window._scroll.horizontalScrollBar().maximum() == 0
    for label in window.guide.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width()), label.text()


def test_nothing_is_imported_by_hand_any_more(window):
    assert "mport" not in text_of(window.guide)


def test_finder_only_points_at_the_file(monkeypatch):
    asked = []
    monkeypatch.setattr(G.QProcess, "startDetached", lambda *call: asked.append(call))
    G.show_in_finder("/a b/profile.ini")
    assert asked == [("/usr/bin/open", ["-R", "/a b/profile.ini"])]


def test_uses_the_names_and_sizes_the_app_has(window):
    text = text_of(window.guide)
    titles = {box.title() for box in window.findChildren(QGroupBox)}
    for title in ("Filament", "Paper test", "First-time setup", "Set up PrusaSlicer"):
        assert title in titles and title in text
    buttons = {button.text() for button in window.findChildren(QPushButton)}
    for name in (*set(places.PLACES) - {places.HELP}, "Load filament", "Print", "STOP", window.paper_test.higher.text(),
                 window.paper_test.lower.text()):
        assert name in buttons and name in text
    profile = bed_height.TEMPLATE.read_text()
    limits = window.worker.limits
    # The glass starts 5 mm behind Y0; the slicer bed ends where the head can reach.
    assert f"0x5,{limits.x_max:g}x5,{limits.x_max:g}x{limits.y_max:g},0x{limits.y_max:g}" in profile
    assert "max_print_height = 120\n" in profile and "no more than 120 mm high" in text
    assert "{" not in text
