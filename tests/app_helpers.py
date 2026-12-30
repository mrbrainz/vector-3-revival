"""Helpers for testing the app window. The fixtures are in conftest.py."""
import time

from PySide6.QtCore import QEventLoop, QPoint, QRect
from PySide6.QtWidgets import QApplication

from vector3 import proof


def run_until(check, limit=20):
    """Let the window run until check() is true."""
    end = time.monotonic() + limit
    while True:
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)
        if check():
            return
        assert time.monotonic() < end, "timed out"
        time.sleep(0.002)


def go(window, place):
    """Open a place from the list, as a person would. What is in another place is never
    "visible", so a test that something is not shown has to be in the right place."""
    window.places.buttons[place].click()
    assert window.place == place


def choose_pla(window):
    """Press PLA once it can be pressed. The app can say "Connected" a moment before it has
    finished connecting. PLA is still grey then, and a press on it is lost."""
    button = window.material.buttons["PLA"]
    run_until(button.isEnabled)
    button.click()
    nothing_in_it(window)


def nothing_in_it(window):
    """Answer the question that comes before PLA while the app does not know what was last in."""
    panel = window.material             # it may be in a place that is not open
    if not panel.question.isHidden() and panel.asking.text() == "Could there be ABS in the nozzle?":
        panel.clean.click()


def where(window, widget):
    """Its rectangle in the window's own middle part, whatever it is inside."""
    middle = window.centralWidget()
    return QRect(widget.mapTo(middle, QPoint(0, 0)), widget.size())


def printer(window):
    return window.connection.port.printer


def heat(window, *commands):
    for command in commands:
        done = window.worker.ask(command)
        run_until(done.done)
        done.result()


def time_to_cool(window):
    """As if the nozzle had had time to cool. On a busy Mac a hot reading from before may still
    come after that, and then the cold ones would look impossible."""
    nozzle = window.worker._nozzle
    with window.connection.port.lock:
        printer(window).nozzle.temp = 24

    def cold():
        if nozzle.odd or (nozzle.degrees or 0) >= 50:
            nozzle.at -= 15 * 60
        return window.worker.too_soon_for_hands() == ""
    run_until(cold)
    wait_reading(window, lambda reading: reading.nozzle is not None and reading.nozzle < 50)


def wait_reading(window, good):
    """Until the app has read a temperature that is good(), and has judged it: that is done
    when the next one comes. Right after a (re)start the printer says 2 C. And a heater that
    was only on between two readings was, for the app, never on."""
    seen = []
    window.worker.reading.connect(seen.append)
    try:
        run_until(lambda: sum(good(each) for each in list(seen)) > 1)
    finally:
        window.worker.reading.disconnect(seen.append)


def prove(key):
    """As if the Stop test had passed on this printer."""
    proof.save(key, dict.fromkeys(proof.FACTS, True), {}, practice=False)


def at_real_speed(port, stop, speed):
    """Press STOP while the bed moves as slowly as the real one. Sped up, it would be at
    the bottom before Stop had given up waiting for an answer."""
    port.speed, before = 1, port.connections
    stop()
    end = time.monotonic() + 3
    while port.connections == before and time.monotonic() < end:
        time.sleep(0.005)
    port.speed = speed


def meddle(window, *commands):
    """Send something past the worker, which would refuse it while a job has the printer."""
    for command in commands:
        window.worker.link.ask(command)


def slow_heat(window):
    """Start an M109 that takes a few seconds. The printer is deaf until it ends."""
    window.connection.port.speed = 10

    def work(supervisor):
        supervisor.expect_busy(60)
        return supervisor.link.ask("M109 S190", timeout=60)
    done = window.worker.submit(work, doing="Heating the nozzle")
    run_until(lambda: printer(window).nozzle.target == 190 and window.connection._doing)
    return done


def asked(window):
    return window._question is not None and window._question.isVisible()


def carry_on_shown(window):
    """In the strip or, after a print, on the Print page. Never on both."""
    strip, page = window.halted.button.isVisible(), window.printing.carry_on.isVisible()
    assert not (strip and page)
    return strip or page


def carry_on(window, limit=20):
    run_until(lambda: carry_on_shown(window), limit)
    (window.halted.button if window.halted.isVisible() else window.printing.carry_on).click()
