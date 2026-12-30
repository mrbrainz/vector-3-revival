"""Keeps a window that the app opens, such as the Mac's file chooser, off the STOP button.

The Mac puts its own file chooser in the middle of the screen, whatever Qt asks for. It
can be moved once it is open, by asking the Mac itself: see move_native().
"""
import ctypes
import ctypes.util

from PySide6.QtCore import QPoint, QRect

from . import computer

GAP = 8


def clear_spot(size, screen, window, bar, stop):
    """Where a box of this size goes: under the bar, or beside or above the window. All are
    rectangles on the screen. The first place that is on the screen and not over Stop."""
    def on_screen(value, low, high, length):
        return max(low, min(value, high - length + 1))
    across = on_screen(bar.center().x() - size.width() // 2, screen.left(), screen.right(), size.width())
    down = on_screen(bar.bottom() + GAP, screen.top(), screen.bottom(), size.height())
    spots = [QPoint(across, bar.bottom() + GAP),
             QPoint(window.right() + GAP, down), QPoint(window.left() - GAP - size.width(), down),
             QPoint(across, window.top() - GAP - size.height()),
             # No room for all of it anywhere there: over the window, but still beside Stop.
             QPoint(across, down), QPoint(stop.left() - GAP - size.width(), down),
             QPoint(stop.right() + GAP, down)]
    for spot in spots:
        if screen.contains(QRect(spot, size)) and not QRect(spot, size).intersects(stop):
            return spot
    return spots[0]             # partly off the screen, but never over Stop


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class _Rect(ctypes.Structure):
    _fields_ = [(name, ctypes.c_double) for name in ("x", "y", "w", "h")]


def move_native(where, screen_height):
    """Move the Mac's own file chooser. `where(width, height)` gives the place of its top left
    corner, from the top left of the main screen. False if there is none to be seen (yet)."""
    if not computer.MAC:
        return False
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
    pointer = ctypes.c_void_p

    def ask(result, to, what, *values, types=()):
        call = ctypes.CFUNCTYPE(result, pointer, pointer, *types)(("objc_msgSend", objc))
        return call(to, objc.sel_registerName(what), *values)
    chooser = objc.objc_getClass(b"NSSavePanel")            # the one for opening is a kind of it
    windows = ask(pointer, ask(pointer, objc.objc_getClass(b"NSApplication"), b"sharedApplication"),
                  b"windows")
    moved = False
    for at in range(ask(ctypes.c_ulong, windows, b"count")):
        each = ask(pointer, windows, b"objectAtIndex:", at, types=(ctypes.c_ulong,))
        if (ask(ctypes.c_bool, each, b"isKindOfClass:", chooser, types=(pointer,))
                and ask(ctypes.c_bool, each, b"isVisible")):
            frame = ask(_Rect, each, b"frame")
            x, y = where(round(frame.w), round(frame.h))
            # The Mac counts from the bottom of the main screen, upwards.
            ask(None, each, b"setFrameTopLeftPoint:", _Point(x, screen_height - y), types=(_Point,))
            moved = True
    return moved
