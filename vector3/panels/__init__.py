"""The areas of the main window, one widget per file.

To add an area, add a file here with:
    class MyPanel(QGroupBox):
        def __init__(self, worker): ...
    PANEL, ORDER = MyPanel, 30      # lower numbers are nearer the top
The window finds it by itself and keeps it as window.<file name>. Nothing else
needs changing. Grey out its controls while worker.in_the_way() gives a reason.
A job that waits for a person in between needs worker.claim(). Connection is always first; temperatures is 10, material 20.
"""
import importlib
import pkgutil


def find_panels():
    """[(file name, widget class)] from top to bottom."""
    found = []
    for each in pkgutil.iter_modules(__path__):
        module = importlib.import_module(f"{__name__}.{each.name}")
        if hasattr(module, "PANEL"):
            found.append((module.ORDER, each.name, module.PANEL))
    return [(name, panel) for _, name, panel in sorted(found, key=lambda f: f[:2])]
