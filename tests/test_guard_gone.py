"""When the crash guard has ended: the pages say so, and doing what they say puts it right.

That nothing heats without it is decided, and tested, in safety.py. This is about the words.
"""
import pytest
import test_filament as filament
import test_setup as setup
from app_helpers import carry_on, carry_on_shown, go, printer, run_until
from test_printing_panel import at, begin, choose, ended, ready  # noqa: F401  (a fixture)
from test_setup import fast  # noqa: F401  (a fixture)

from vector3 import link as L
from vector3 import places
from vector3 import printjob as P
from vector3.safety import Supervisor
from vector3.worker import (GUARD_AND_PRINT, GUARD_BACK, GUARD_ENDED, GUARD_GONE, GUARD_HAD, GUARD_NEXT,
                            IF_AGAIN, NO_GUARD)


def end_guard(window):
    """As if something outside the app had ended it."""
    guard = window.worker.supervisor._guard
    guard.kill()
    guard.wait(5)


def plain(label):
    """Without the invisible marks that let a long name break."""
    return label.text().replace("\u200b", "")


def of_a_print(words):
    """What was done comes first, so "It" would be the app."""
    return (words.replace(NO_GUARD, GUARD_AND_PRINT).replace(GUARD_HAD, GUARD_AND_PRINT)
            .replace("It turns the heaters off", "The guard turns the heaters off"))


def heaters_off(window):
    return printer(window).nozzle.target == printer(window).bed.target == 0


def do_what_it_says(window, halfway=lambda: None):
    """Go to Printer, press Disconnect, then connect again."""
    go(window, places.PRINTER)
    panel, worker = window.connection, window.worker
    run_until(lambda: panel.disconnect_button.isVisible() and panel.disconnect_button.isEnabled()
              and "Press Disconnect" in panel.detail.text())
    assert panel.heading.isVisible() and panel.heading.text() == "The app's crash guard is not running"
    assert "Press Disconnect" in panel.detail.text() and "Go to Printer" not in panel.detail.text()
    panel.disconnect_button.click()
    run_until(lambda: worker.link.state == L.DISCONNECTED and panel.button.isVisible()
              and panel.button.isEnabled())
    halfway()
    panel.button.click()
    run_until(lambda: worker.link.state == L.READY and not worker.doing and not worker.guard_gone)
    run_until(lambda: panel.heading.text() == "Connected")
    assert "Press Disconnect" not in panel.detail.text() and not window.halted.isVisible()


def prints(ready):  # noqa: F811
    window, _ = ready
    go(window, places.PRINT)
    run_until(lambda: window.printing._nozzle is not None and window.printing._nozzle < 100, 60)
    if window.printing.another.isVisible():
        window.printing.another.click()
    panel = begin(ready)
    assert ended(panel).kind == P.FINISHED


def test_before_a_print(ready):  # noqa: F811
    window, path = ready
    go(window, places.PRINT)
    choose(window, path)
    window.printing.accept.click()
    window.printing.clear_bed.click()
    assert window.printing.print.isEnabled()
    end_guard(window)
    run_until(lambda: window.printing.why_not.text() == GUARD_GONE)
    assert not window.printing.print.isEnabled() and window.printing.why_not.isVisible()
    run_until(lambda: window.places.buttons[places.PRINT].status == "Not ready"
              and window.places.buttons[places.PRINTER].status == "Connect again")
    assert heaters_off(window)
    do_what_it_says(window)
    prints(ready)


def test_just_as_print_is_pressed(ready, monkeypatch):  # noqa: F811
    """The page had not heard yet. The app still refuses to heat."""
    window, path = ready
    go(window, places.PRINT)
    choose(window, path)
    window.printing.accept.click()
    window.printing.clear_bed.click()
    with monkeypatch.context() as patch:
        patch.setattr(type(window.worker), "guard_gone", False)
        end_guard(window)
        window.printing.print.click()
        ending = ended(window.printing)
    assert (ending.heading, ending.detail) == ("The print did not start", GUARD_GONE)
    assert heaters_off(window) and "M190" not in " ".join(printer(window).executed)
    do_what_it_says(window)
    assert plain(window.printing.ended_detail) == GUARD_BACK.format("the print did not start")


@pytest.mark.parametrize("carry_on_first", [False, True])
def test_during_a_print(ready, carry_on_first):  # noqa: F811
    """The strip says "Carry on", the page says "Printer". Either may be done first."""
    window, _ = ready
    go(window, places.PRINT)
    panel = begin(ready)
    at(panel, P.PRINTING)
    end_guard(window)
    ending = ended(panel)
    assert ending.heading == "The print has failed" and ending.kind == P.FAILED
    assert ending.detail.startswith(f"{GUARD_GONE}\n\nHeaters are off.") and ending.heaters_off
    assert "The bed was not lowered" in ending.detail and P.START_AGAIN in ending.detail
    assert heaters_off(window)
    run_until(lambda: carry_on_shown(window))
    assert window.printing.how_it_went == ending.heading        # what the strip says elsewhere
    if carry_on_first:
        carry_on(window)
        run_until(lambda: not carry_on_shown(window) and not window.worker.link.gate.stopped)
    page = panel.ended_detail
    run_until(lambda: plain(page).startswith(of_a_print(GUARD_GONE)))
    do_what_it_says(window, lambda: run_until(lambda: plain(page).startswith(of_a_print(GUARD_NEXT))))
    go(window, places.PRINT)            # it no longer asks for what has been done
    assert page.isVisible() and plain(page).startswith(GUARD_BACK.format("the app stopped the print")) and IF_AGAIN not in plain(page)
    assert "The bed was not lowered" in plain(page)
    prints(ready)


def test_other_endings_keep_their_words(ready):  # noqa: F811
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    window.worker.supervisor.stop("The nozzle is too hot.")
    ending = ended(panel)
    assert ending.heading == "The print has failed" and "crash guard" not in ending.detail


def test_before_and_during_loading_filament(connected):
    go(connected, places.FILAMENT)
    panel = filament.hot(connected) or connected.filament
    end_guard(connected)
    run_until(lambda: panel.step == panel.ENDED)
    assert panel.heading.text() == "Loading stopped" and GUARD_GONE in panel.words.text()
    run_until(lambda: heaters_off(connected) and connected.halted.isVisible())
    run_until(lambda: "Heaters are off" in panel.words.text())
    assert panel.words.text().startswith(GUARD_GONE)            # still, once the stop is over
    do_what_it_says(connected)
    go(connected, places.FILAMENT)
    assert panel.step == panel.ENDED and panel.words.text().startswith(GUARD_BACK.format("the app stopped here"))
    panel.back.click()
    assert "crash guard" not in panel.words.text()


def test_during_the_stop_test(fast):  # noqa: F811
    setup.practise(fast)
    setup.to_heat(fast)
    end_guard(fast)
    run_until(lambda: GUARD_GONE in fast.setup.status.text() and not fast.setup.main.isEnabled())
    do_what_it_says(fast)
    assert fast.setup.test is None and "did not pass" in fast.setup.note.text()
    assert IF_AGAIN not in fast.setup.note.text()


def test_the_words_belong_to_what_safety_says():
    """If safety.py changes its words, these pages must follow."""
    with open(Supervisor.connect.__code__.co_filename) as file:
        source = file.read()
    assert all(f'"{reason}"' in source for reason in GUARD_ENDED)
    assert GUARD_GONE.endswith(IF_AGAIN)


def test_the_notification_says_what_the_page_says(ready, monkeypatch):  # noqa: F811
    from vector3 import notify
    told = []
    monkeypatch.setattr(notify, "tell", lambda heading, words: told.append(heading))
    window, _ = ready
    panel = begin(ready)
    at(panel, P.PRINTING)
    end_guard(window)
    assert ended(panel).heading == "The print has failed" and told == ["The print has failed"]
