"""What the person chose in Settings. Kept in settings.toml, in their settings folder.

Only how the app behaves. No heat limit and nothing that keeps the printer safe is here.
"""
import tomllib

from . import chosen

FILE = chosen.SETTINGS / "settings.toml"


def connect_at_start():
    """Off, unless the file says clearly that it is on."""
    try:
        return tomllib.loads(FILE.read_text(encoding="utf-8")).get("connect_at_start") is True
    except (OSError, ValueError):
        return False


def set_connect_at_start(on):
    """Raises OSError if it could not be saved. It then stays as it was."""
    chosen.write(FILE, "# Chosen under Settings in the Vector 3 app.\n"
                 f"connect_at_start = {'true' if on else 'false'}\n")
