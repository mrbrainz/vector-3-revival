# Vector 3 Revival

Mac desktop app for an Eaglemoss Vector 3 3D printer. Python 3.12, PySide6 (Qt) for the window, Printrun (`printcore`) for the printer link. No web server. The owner is new to 3D printing: use plain words in the UI and in replies.

## Layout
- `docs/backlog.js` — every to-do, as tickets. Board: `docs/backlog.html`.
- `tools/backlog.mjs` — backlog CLI (Node, no deps).
- `vector3/link.py` — the only code that talks to the printer (wraps Printrun).
- `vector3/safety.py` — `Supervisor`: what the app uses to connect, watch the heaters and Stop. `vector3/guard.py` is its separate crash guard.
- `vector3/gate.py` — safety gate every command passes, enforced inside `link.py`.
- `vector3/app.py` — the app (`.venv/bin/python -m vector3.app`). `window.py` has the fixed bar (temperatures, STOP, PRACTICE), the messages and the list of places (`places.py`); each widget in `panels/` names its place, and one place shows at a time. Change place only through `open_place()`: hiding the filament panel turns its heat off, so it asks first; `worker.py` does all printer work off the UI thread.
- `vector3/style.py` — the whole look (Workshop). Widgets name a role; they never set their own colours or fonts. Red is only for Stop and danger.
- `vector3/filecheck.py` — checks a print file. `vector3/mid_air.py` — finds walls printed over nothing, for the supports warning. `vector3/printjob.py` — prints it. `panels/printing.py` — the Print page, one of five pages at a time (`_page()`); its words are in `print_words.py`. `panels/trouble.py` — the danger page: while heat may still be on it takes the place of everything but the top bar. The window decides when, in `_show_danger()` and `_danger_over()`. `chooser.py` keeps the file chooser off STOP. `vector3/preview.py` draws the part, on a thread of its own; `panels/picture.py` shows it on the page. No decision may depend on it. `vector3/paper_test.py` — the paper test steps; `vector3/levelling.py` — Level the corners; `panels/paper_test.py` shows both as cards (turning one sends nothing), with the drawings of `panels/bed_pictures.py`.
- `vector3/ports.py` — finds USB devices without opening one; the owner chooses their printer once (`chosen.py` keeps it, and the settings folder). `gate.py` refuses heat and movement until the printer answers like a known Vector 3. `REAL_PRINTER_ALLOWED` is on since B14; only the owner may change it. Tests never open a real port (`tests/no_real_ports.py`).
- `vector3/early_raise.py` — brings the bed up while the printer heats. `vector3/cooling.py` — when the part can come off; `vector3/notify.py` — Mac notifications. `vector3/mac_notify.py` — a separate small program that sends them in the app's own name; never import it in the app, as a fault in it can end the whole program. `tools/make_mac_app.py` — builds `Vector 3.app`; `vector3/panels/applications.py` is its button, in Settings.
- `vector3/stop_test.py` — the Stop test, and `proof.py` its record: no heat or print on a real printer until it passed there. `panels/setup.py` — first-time setup: a list of the steps and a page for each. Looking at a page marks nothing. While the Stop test wants STOP pressed (`asks`), the window says so above every other place.
- `vector3/moves.py` — careful bed and head moves for panels. Its `home()` tells the app once the printer has confirmed that the bed is down (`worker.bed_lowered`). `vector3/bed_height.py` — the measured bed height, one per printer, kept in the settings folder with the finished slicer profile. `vector3/file_height.py` — puts the current height in each print as it is sent.
- `vector3/past_prints.py` — the list of past prints, one small file each. It waits for the disk, so the app only uses it through `vector3/record.py`, which has a thread of its own and records each print; the page is `panels/past.py`, and `panels/turned_out.py` asks how a print turned out.
- `vector3/last_in.py` — which plastic was last in the nozzle, for each printer. PLA never goes over ABS by itself.
- `vector3/filament_left.py` — how much filament is left, for PLA and ABS apart, or "not known". Each print and loading on the real printer comes off once, through `vector3/record.py`; the page is `panels/spool.py`.
- `vector3/slicer_presets.py` — puts our settings into PrusaSlicer's own folder, never without asking; `panels/slicer.py` is its page. Only the app with the person's own settings folder finds the real one: see `slicer_folder()`.
- `vector3/went_wrong.py` — the words for "What went wrong": problems, fixes and where each tip comes from. `panels/help_print.py` shows them, one step at a time, with the drawings of `panels/wrong_pictures.py`.
- `vector3/fake_printer.py` — pretend printer. Tests: `.venv/bin/python tools/test.py` (side by side, under 2 min; add file names while working, run all before updating main).
- `printer/` — slicer profile TEMPLATE (no height in it; never import it), and one printer's diary (`NOTES.md`) and old checklist. `docs/guide.md` is the guide for any owner.

## Rules
- Every to-do lives in `docs/backlog.js`, nowhere else (not in code comments or this file). New work = new ticket.
- Ticket fields, in order: `id, order, phase, size, status, depends, read, title, description, done_when` (+ optional `note`).
  Status: Backlog, Ready, In progress, Blocked, Done, Won't fix. Size: XS <1h, S half day, M 1–2 days, L several days, XL split it. 
- Limit prose and non-relevant current work context specifics when completing tickets
- Don't read `docs/archive/` unless you need a closed ticket's detail.
- Keep this file short: rules and current state only. History belongs in ticket `note`s and git log, not here.

## Printer safety (mains power and heaters; overrides ticket text)
- Any script run outside `tools/test.py` must set `VECTOR3_SETTINGS` to a temporary folder first: without it, it can overwrite the owner's chosen printer and bed height (this happened on 2026-12-17).
- Develop against the fake printer. Never heat, move or change state on the real printer until the owner has seen the exact commands and confirmed they are beside it.
- Limits live in `vector3/limits.toml`: PLA 210/60 C (start at 190/50), ABS 230/80 C (unlocked by the owner, B90; the manual says 240-260/90-100). `[hot]` holds the rules for a nozzle set over 210 C, whatever plastic is chosen. `[jam]` allows 225 C for PLA too, only while a jam is being cleared: `Supervisor.begin_jam()`, one heating at a time, ended by turning the heat off (B100). The job is `jam.py` (B101), its page `panels/jam.py` (B62), shown instead of the Filament card. Cut heat at 15 C over the nozzle target or 10 C over the bed target. Only the owner can change or unlock them.
- Never leave a heater on. Every exit path, including errors, sends `M104 S0` and `M140 S0`.
- No firmware flashing or EEPROM writes (`M500`, `M502`). The power switch is the only real emergency stop; the UI must say so.

## Printer facts
- `/dev/cu.usbserial-A94RR9HL`, 115200 baud. Opening the port resets the board: send nothing until `PrinterHeight` (about 13 s), or it starts late or not at all. Position is then unknown until `G28`.
- Hood up: no replies, and commands already sent run when it closes.
- +Z moves the bed DOWN. `G28 Z` homes at the bottom and sets Z=120; true height is 133.36 (paper test 133.56, then fine-tuned 0.2 mm higher), to be re-measured after taping or levelling. A metal clip stands above the glass at the front centre: keep the nozzle at Y15 or more when low.
- Z sticks at one low spot: move Z at F150. The slicer bed is 140 x 135 mm (X 0-140, Y 5-140), measured 2026-12-18; the gate allows 0-140.
- Firmware turns the nozzle fan on at boot (`M107` stops it). The heatsink fan is always on.
- The first one or two `M105` replies after a reset show `B:2`: ignore them. `EC:1, Hotend` means the nozzle sensor is unplugged.
- The SD card fails at boot, so prints go over USB.
- Every command ever sent to the printer is logged in `printer/NOTES.md`. It is long: grep it. Raw logs, photos and the published firmware (`ref/`) are in `../vector-3/vector3/`.

## Working lean with tokens
- Read only what the ticket needs: its `read` refs and the files you'll change. No exploratory sweeps of the repo.
- Read large files with offset/limit or grep for the part you need; never re-read a file you just wrote or edited.
- Keep command output small: `| tail -n 5`, `grep -c`, `--quiet`/`-q` flags. Never dump whole logs, JSON blobs or HTML responses; print status codes or one matching line.
- Batch independent tool calls in one message; chain related shell steps in one command.
- Prefer small targeted edits over rewriting whole files.
- No subagents unless the user asks.
- Keep replies short: what changed, how it was verified, what's next. No restating the plan or the code.
- Ticket `note`s: 1–3 sentences (what changed, how verified, limits). No narration.

## Status (max 3 lines; replace, never append)
- Cube and two Benchies printed with no faults; the tuned profile and 133.36 mm are proven. In the new version the owner must first choose their printer and do the Stop test. Waiting for the owner at the printer: B46 and B47 (new bed moves, one real print), B18 (Z jump), B20 (hotter), B31 (measure the clips).
