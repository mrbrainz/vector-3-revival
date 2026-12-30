"""Which ports are pretend printers that this very app has started.

Any other port counts as a real printer: see ports.is_real(). So a port that nobody has
thought of is locked until the Stop test has passed, whatever a computer calls it. Only
FakePort may add one here, just before its link is there to be opened.
"""
import os

_made = {}      # the link that is opened: every terminal of our own that it has led to


def add(link, terminal):
    _made.setdefault(link, set()).add(terminal)


def is_ours(port):
    """Asks what the link leads to now, as anything could have been put in its place.

    With the pretend cable pulled out, or the pretend printer closed, there is no link. It
    is still ours then: there is nothing else to open.
    """
    ours = _made.get(port) if isinstance(port, str) else None
    if ours is None:
        return False
    try:
        return os.readlink(port) in ours
    except FileNotFoundError:
        return True
    except OSError:
        return False                    # there is something, but not our link
