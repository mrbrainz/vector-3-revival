"""The panels of the main window, one widget per file, each in a place in the list.

To add a panel, add a file here with:
    class MyPanel(QGroupBox):
        def __init__(self, worker): ...
    PANEL, ORDER, PLACE = MyPanel, 30, places.BED   # lower numbers are nearer the top
The window finds it by itself and keeps it as window.<file name>. Nothing else
needs changing. Only one place shows at a time, so a panel can be hidden while its job
goes on: the filament panel turns its heat off then. Grey out its controls while worker.in_the_way() gives a reason.
A job that waits for a person in between needs worker.claim(). Connection and the temperatures are made by the window itself.
"""
import importlib
import pkgutil


def find_panels():
    """[(file name, place, widget class)] from top to bottom."""
    found = []
    for each in pkgutil.iter_modules(__path__):
        module = importlib.import_module(f"{__name__}.{each.name}")
        if hasattr(module, "PANEL"):
            found.append((module.ORDER, each.name, module.PLACE, module.PANEL))
    return [each[1:] for each in sorted(found, key=lambda f: f[:2])]
