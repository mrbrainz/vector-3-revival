"""Importing this makes it impossible for the program to open a real serial port."""
import sys

tried = []


def _real(thing):
    if isinstance(thing, bytes):
        thing = thing.decode(errors="replace")
    return isinstance(thing, str) and ("/dev/cu." in thing or "/dev/tty." in thing)


def _check(event, args):
    if event == "open" and _real(args[0]):
        tried.append(args[0])
    elif event == "os.system" and _real(args[0]):
        tried.append(args[0])
    elif event == "subprocess.Popen" and "lsof" not in str(args[0]):
        words = args[1] if isinstance(args[1], (list, tuple)) else [args[1]]
        if not any(map(_real, words)):
            return
        tried.append(str(words))
    else:
        return
    raise PermissionError(f"A test tried to use a real port: {tried[-1]}")


sys.addaudithook(_check)
