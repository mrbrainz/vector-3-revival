# Vector 3 Revival

A simple Mac app for an old Eaglemoss Vector 3 3D printer. It will open in its own window (built with Qt), with guided steps for moving the bed, the paper test, loading filament and printing.

**Status: early. The app window opens and works with a pretend printer only.** See `docs/backlog.html` for the plan.

- Uses [Printrun](https://github.com/kliment/Printrun) to talk to the printer.
- Models are still sliced in PrusaSlicer.
- The printer's power switch is the real emergency stop. No button in the app replaces it.

## Setting up Python

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tools/test.py
```

To open the app, double-click `Open Vector 3.command`. It also does the setup above if needed. Or type:

```bash
.venv/bin/python -m vector3.app
```

To try the pretend printer by hand, ten times faster than real life:

```bash
.venv/bin/python -m vector3.fake_printer --speed 10
```

## Licence

Not chosen yet. Printrun is GPL v3 or later, so if this app is ever shared, it would need a compatible licence.
