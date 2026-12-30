"""Shared by all tests: no real ports, ever, and a window on the pretend printer."""
import os
import shutil
import subprocess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import no_real_ports
import pytest
from app_helpers import choose_pla, printer, run_until

from vector3 import bed_height



@pytest.fixture(autouse=True)
def no_real_port_is_opened():
    """Fails the test even if the app swallowed the error."""
    no_real_ports.tried.clear()
    yield
    tried = list(no_real_ports.tried)
    no_real_ports.tried.clear()
    assert not tried, f"tried to use a real port: {tried}"


@pytest.fixture(autouse=True)
def applications(tmp_path, monkeypatch):
    """Never the person's real one: their own Vector 3.app may be in there. Nor does Finder open.
    Its card shows in every test, also where they run in a git worktree or from Vector 3.app."""
    from vector3.panels import applications
    monkeypatch.setattr(applications, "show_in_finder", lambda path: None)
    monkeypatch.setattr(applications, "FOLDER", tmp_path / "Applications")
    monkeypatch.setattr(applications, "ROOT", tmp_path)
    monkeypatch.delenv("VECTOR3_APP", raising=False)
    return applications.FOLDER


@pytest.fixture(autouse=True)
def new_settings():
    """Each test starts as a new person would. The settings folder is a temporary one."""
    assert "vector3-test-settings-" in bed_height.SETTINGS.name         # never the real one
    shutil.rmtree(bed_height.SETTINGS, ignore_errors=True)


@pytest.fixture(autouse=True)
def told(monkeypatch):
    """The Mac notifications, as (title, message). None is ever really sent."""
    from vector3 import notify
    messages = []
    monkeypatch.setattr(notify, "tell", lambda *words: messages.append(words))
    return messages


@pytest.fixture
def pretended(monkeypatch):
    """The name of a pretend printer. Only a name: there is nothing to open."""
    from vector3 import pretend
    monkeypatch.setitem(pretend._made, "/dev/ttys999", {"/dev/ttys999"})
    return "/dev/ttys999"


@pytest.fixture
def window(tmp_path):
    from PySide6.QtWidgets import QApplication

    from vector3.fake_printer import FakePort
    from vector3.ports import Found
    from vector3.window import MainWindow
    from vector3.worker import PrinterWorker

    QApplication.instance() or QApplication([])
    worker = PrinterWorker(poll=0.05, guard_args=["--quiet"], log_dir=tmp_path,
                           start_timeout=3, quiet=0.1)
    made = MainWindow(worker, make_port=lambda: FakePort(speed=50), look=Found, close_wait=6)
    made.show()
    yield made
    made.safe_to_close = True
    made.close()
    if made.connection.port:
        printer(made).silent = False            # so that tidying up is quick
        made.connection.port.speed = 50
    worker.finish()
    if worker._close_thread:
        worker._close_thread.join(20)
        assert not worker._close_thread.is_alive()
    if made.connection.port:                    # a failed heat-off leaves its guard trying
        subprocess.run(["pkill", "-KILL", "-f", f"guard.py {made.connection.port.path}"])
    made.connection.close_port()
    assert not worker._thread.is_alive()


@pytest.fixture
def connected(window):
    from vector3 import link as L
    window.connection.button.click()
    run_until(lambda: window.worker.link.state == L.READY
              and window.temperatures.bed.value.text() == "21 °C")
    choose_pla(window)
    run_until(lambda: window.worker.link.gate.material and not window.connection._doing)
    return window
