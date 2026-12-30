# Vector 3 Revival

A simple Mac app for an old Eaglemoss Vector 3 3D printer. It will open in its own window (built with Qt), with guided steps for moving the bed, the paper test, loading filament and printing.

**Status: early. The app window opens and works with a pretend printer only.** See `docs/backlog.html` for the plan.

New to the printer? Read [the owner's guide](docs/guide.md): how it behaves, getting the bed ready, loading filament, common faults and switching off safely.

- Uses [Printrun](https://github.com/kliment/Printrun) to talk to the printer.
- Models are still sliced in PrusaSlicer.
- The printer's power switch is the real emergency stop. No button in the app replaces it.

## Installing the download (Mac)

For people who only want to use the app. It needs a Mac with macOS 26 or later, and nothing else.

1. Open the Apple menu, then About This Mac. If it says Chip, get "Apple chip". If it says Processor, get "Intel".
2. Open that disk image, and drag Vector 3 to Applications.
3. Open Vector 3 from your Applications folder. The Mac refuses the first time, as it does not know who made the app. Choose Done, not Move to Trash.
4. Open System Settings, then Privacy & Security, and scroll down to Security. Press Open Anyway beside the name Vector 3. Do that within an hour, and give your password. You do this only once for each version.

Did you make a Vector 3 app from the project folder before? It is in the Applications folder of your home folder. Put that one in the Trash and use only the new one. Your settings, bed height and Stop test stay.

If the app does not open, the reason is at the end of `app.log`. To find it: in Finder choose Go, then Go to Folder, and type `~/Library/Logs/Vector 3`.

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

To have it as a Mac app, with its own icon and no Terminal window, open Settings in the app and press **Put it there**. Keep this project folder where it is. Or type:

```bash
.venv/bin/python tools/make_mac_app.py ~/Applications
```

To make the disk images of the download (this fetches about 165 MB the first time):

```bash
.venv/bin/python tools/make_download.py FOLDER --release
```

To try the pretend printer by hand, ten times faster than real life:

```bash
.venv/bin/python -m vector3.fake_printer --speed 10
```

## Licence

Not chosen yet. Printrun is GPL v3 or later, so if this app is ever shared, it would need a compatible licence.
