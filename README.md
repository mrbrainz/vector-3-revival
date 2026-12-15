# Vector 3 Revival

A simple control page for an old Eaglemoss Vector 3 3D printer. It will run on a Mac and open in the browser, with guided steps for moving the bed, the paper test, loading filament and printing.

**Status: early. There is a pretend printer for testing, but no control page yet.** See `docs/backlog.html` for the plan.

- Uses [Printrun](https://github.com/kliment/Printrun) to talk to the printer.
- Models are still sliced in PrusaSlicer.
- The printer's power switch is the real emergency stop. No button in the app replaces it.

## Setting up Python

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
```

To try the pretend printer by hand, ten times faster than real life:

```bash
.venv/bin/python -m vector3.fake_printer --speed 10
```
