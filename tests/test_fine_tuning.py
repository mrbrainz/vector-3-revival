"""The buttons that set the nozzle a little higher or lower after a print."""
import shutil

import pytest
from app_helpers import meddle, prove, run_until
from test_bed_height import CUBE, PRINTER, files  # noqa: F401  (temporary copies of everything saved)

from vector3 import bed_height
from vector3.gate import Limits


def press(window, button):
    assert button.isEnabled()
    button.click()
    assert not button.isEnabled()               # one press, one step
    run_until(lambda: not window.paper_test._nudging and not window.paper_test._doing)


@pytest.fixture
def measured(files, window):  # noqa: F811
    bed_height.save(133.56, 134.1)
    window.worker.limits.z_bottom = 133.56
    window.paper_test._show()
    return window


def test_without_the_printer(measured):
    panel = measured.paper_test
    press(measured, panel.higher)
    assert measured.worker.limits.z_bottom == Limits().z_bottom == bed_height.in_profile() == 133.46
    assert "from 133.56 to 133.46" in panel.text.text() and "Set up PrusaSlicer" in panel.text.text()
    assert "0.1 mm higher than" in panel.tuned.text()
    for _ in range(2):
        press(measured, panel.lower)
    assert Limits().z_bottom == 133.66
    assert not panel.lower.isEnabled() and panel.higher.isEnabled()


def test_needs_a_paper_test(files, window):  # noqa: F811
    window.paper_test._show()
    assert "paper test first" in window.paper_test.tuned.text()
    assert not window.paper_test.higher.isEnabled()


def test_not_on_the_pretend_printer(files, connected):  # noqa: F811
    bed_height.save(133.56, 134.1)
    connected.paper_test._show()
    assert "pretend printer" in connected.paper_test.tuned.text()
    assert not connected.paper_test.higher.isEnabled()


def test_connected(files, connected, monkeypatch):  # noqa: F811
    monkeypatch.setattr("vector3.panels.paper_test.ports.is_real", lambda port: True)
    bed_height.save(133.56, 134.1)
    worker, panel = connected.worker, connected.paper_test
    worker.limits.z_bottom = 133.56
    prove(PRINTER.key)
    meddle(connected, "G28", "M104 S190")
    panel._show()
    assert not panel.higher.isEnabled() and "heaters off" in panel.tuned.text()
    meddle(connected, "M104 S0")
    panel._show()
    press(connected, panel.higher)
    assert Limits().z_bottom == worker.limits.z_bottom == 133.46
    assert not worker.link.gate.state.homed     # its position was worked out from the old height
    claim = worker.claim("Something else")
    run_until(lambda: not panel.higher.isEnabled())
    claim.release()


def test_a_file_already_open_is_checked_again(files, connected, tmp_path, monkeypatch):  # noqa: F811
    """The new height is put in and shown, without anybody pressing Print."""
    monkeypatch.setattr("vector3.panels.paper_test.ports.is_real", lambda port: True)
    bed_height.save(134.1, 134.1)
    part = shutil.copy(CUBE, tmp_path / "part.gcode")
    printing = connected.printing
    printing.load(str(part))
    run_until(lambda: printing._job and not printing._doing)
    assert "already has the current height" in printing.height.text()
    printing.accept.setChecked(True)
    printing.clear_bed.setChecked(True)
    old = printing._job
    connected.paper_test._show()
    press(connected, connected.paper_test.higher)
    run_until(lambda: printing._job not in (None, old) and not printing._doing)
    assert "sliced at 134.10 mm; the app will use 134.00 mm" in printing.height.text()
    assert "out of date" not in printing.findings.text()
    assert not printing.running and not printing.accept.isChecked()
    assert not printing.clear_bed.isChecked()


def test_a_full_disk_is_owned_up_to(measured, monkeypatch):
    real = bed_height._write

    def full(path, text):
        if path == bed_height.PROFILE:
            raise OSError("No space left on device")
        real(path, text)
    monkeypatch.setattr(bed_height, "_write", full)
    panel = measured.paper_test
    press(measured, panel.higher)
    assert "No space left" in panel.text.text() and "different bed height" in panel.text.text()
    assert measured.worker.limits.z_bottom == Limits().z_bottom == 133.46
    assert not panel.higher.isEnabled()         # put the profile right first
