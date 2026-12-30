"""The places in the list down the side of the window, in order."""
SET_UP, PRINT, FILAMENT, BED, PAST, HELP, PRINTER, SETTINGS = (
    "Set up", "Print", "Filament", "Bed", "Past prints", "Help", "Printer", "Settings")
PLACES = (SET_UP, PRINT, FILAMENT, BED, PAST, HELP, PRINTER, SETTINGS)
JAM = "Clear a jam"             # not a place of its own: it opens on the Filament page

THE_PRINT = "The print"         # what a print is called while it has the printer


def not_said_yet(reason):
    """Why a panel cannot be used, unless it is the print: the strip above the page says that."""
    return "" if reason.startswith(f"{THE_PRINT} is using") else reason
