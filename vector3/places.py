"""The places in the list down the side of the window, in order."""
SET_UP, PRINT, FILAMENT, BED, HELP, PRINTER = (
    "Set up", "Print", "Filament", "Bed", "Help", "Printer")
PLACES = (SET_UP, PRINT, FILAMENT, BED, HELP, PRINTER)

THE_PRINT = "The print"         # what a print is called while it has the printer


def not_said_yet(reason):
    """Why a panel cannot be used, unless it is the print: the strip above the page says that."""
    return "" if reason.startswith(f"{THE_PRINT} is using") else reason
