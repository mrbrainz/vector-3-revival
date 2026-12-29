"""The look of the app: readable in light and dark, and Stop always the loudest thing."""
import re
from pathlib import Path

import pytest
from app_helpers import where
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QScrollArea

from vector3 import style

CODE = Path(style.__file__).parent


def contrast(one, other):
    def light(colour):
        parts = (QColor(colour).redF(), QColor(colour).greenF(), QColor(colour).blueF())
        r, g, b = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("c", [style.LIGHT, style.DARK], ids=["light", "dark"])
def test_everything_can_be_read(c):
    pairs = [(c["text"], c[back]) for back in ("bench", "pegs", "panel", "hover", "bar")]
    pairs += [(c["soft"], c["panel"]), (style.INK, c["accent"]), (style.CREAM, c["head"]), (style.DIM, c["head"])]
    pairs += [("#ffffff", back) for back in (style.STOP, *style.BANNERS.values())]
    for text, back in pairs:
        assert contrast(text, back) >= 4.5, (text, back)


def test_only_stop_and_danger_are_red():
    used = {v for c in (style.LIGHT, style.DARK) for k, v in c.items() if k != "stop_edge"}
    for colour in used | {style.BANNERS["halted"], style.BANNERS["notice"]}:
        hue, strong = QColor(colour).hslHue(), QColor(colour).hslSaturation() > 90
        assert not (strong and (hue < 20 or hue > 340)), colour


def test_the_look_is_set_in_one_place():
    for file in (*CODE.glob("*.py"), *CODE.glob("panels/*.py")):
        if file.name != "style.py":
            assert not re.search(r"setStyleSheet|setFont\(|setPointSize|#[0-9a-f]{6}\b", file.read_text()), file


def colour_of(window):
    """What is really painted at the very edge of the window, and on the Stop button."""
    picture = window.grab().toImage()
    ratio, stop = picture.devicePixelRatio(), where(window, window.stop)
    return (picture.pixelColor(1, 1).name(),
            picture.pixelColor(int((stop.left() + 12) * ratio), int(stop.center().y() * ratio)).name())


def test_follows_the_mac_between_light_and_dark(window, monkeypatch):
    for dark, c in ((False, style.LIGHT), (True, style.DARK), (False, style.LIGHT)):
        monkeypatch.setattr(style, "is_dark", lambda: dark)
        QApplication.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Unknown)
        QApplication.processEvents()
        assert colour_of(window) == (c["bench"], style.STOP)


def test_stop_stays_in_sight_in_the_smallest_window(window):
    window.danger.say("The heaters may still be on. " * 4)
    window.halted.say("The printer is stopped. " * 4)
    window.notice.say("Something went wrong. " * 4)
    window.resize(1, 1)
    QApplication.processEvents()
    stop, scroll = window.stop, window.findChild(QScrollArea)
    assert window.centralWidget().rect().contains(where(window, stop)) and stop.isEnabled()
    assert scroll.horizontalScrollBar().maximum() == 0      # nothing cut off at the side


def test_icon_is_drawn(window):
    assert not style.app_icon().isNull() and Path(style.TICK).exists()
