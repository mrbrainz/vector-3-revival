// Active backlog. Models: read this file; completed_ids resolves Done dependencies without archive reads.
// Complete a ticket here, then run: node tools/backlog.mjs sync
window.BACKLOG = {
 "title": "Vector 3 Revival Backlog",
 "phases": [
  {
   "id": "A1",
   "name": "Foundation"
  },
  {
   "id": "A2",
   "name": "Printer link and safety"
  },
  {
   "id": "A3",
   "name": "App window"
  },
  {
   "id": "A4",
   "name": "Guided steps"
  },
  {
   "id": "A5",
   "name": "Printing"
  },
  {
   "id": "A6",
   "name": "At the printer"
  },
  {
   "id": "A7",
   "name": "Later"
  },
  {
   "id": "A8",
   "name": "For any Vector 3 owner"
  },
  {
   "id": "A9",
   "name": "A well-designed app"
  }
 ],
 "completed_ids": [
  "B01",
  "B02",
  "B03",
  "B04",
  "B05",
  "B06",
  "B07",
  "B08",
  "B09",
  "B10",
  "B11",
  "B12",
  "B13",
  "B14",
  "B15",
  "B16",
  "B17",
  "B19",
  "B21",
  "B22",
  "B23",
  "B24",
  "B25",
  "B26",
  "B27",
  "B28",
  "B29",
  "B30",
  "B32",
  "B33",
  "B34",
  "B35",
  "B36",
  "B37",
  "B38",
  "B39",
  "B40",
  "B41",
  "B42",
  "B44",
  "B48",
  "B49",
  "B50"
 ],
 "activities": [
  {
   "id": "B18",
   "order": 18,
   "phase": "A6",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "CONTEXT.md",
    "printer/NOTES.md"
   ],
   "title": "Fix the Z jump at the low sticky spot",
   "description": "The bed still jumps at one low height on the way up. Find whether it is the rod, a guide or something catching. A jump during a print would ruin the height.",
   "done_when": "Five slow full-height trips with no jump, and the height repeats afterwards."
  },
  {
   "id": "B20",
   "order": 20,
   "phase": "A7",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B14",
    "B17",
    "B34"
   ],
   "read": [
    "CONTEXT.md",
    "printer/NOTES.md"
   ],
   "title": "Test hotter, then unlock ABS",
   "description": "The manual allows ABS at 240-260 C nozzle and 90-100 C bed; we have only tested to 198 C. Before going hotter: check for nozzle leaks, find out whether the print head has a PTFE liner (it can give off harmful fumes from about 240-250 C), arrange ventilation, and have Stop and the watchdog proven. Then small supervised steps. The published firmware has its own heater watch switched off.",
   "done_when": "Each step up is logged and the owner has decided. If yes, ABS is unlocked in limits.toml.",
   "note": "[after_off] highest = 225 in limits.toml suits PLA only: ABS needs its own number."
  },
  {
   "id": "B31",
   "order": 31,
   "phase": "A6",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/filecheck.py",
    "vector3/limits.toml"
   ],
   "title": "Keep prints off the metal clip",
   "description": "A metal clip stands above the glass at the front centre of the bed. The file check does not know about it, so a wide part could send the nozzle into it. Have the owner measure how far it reaches, then refuse files that go low over it. Check the two small black clips at the back too.",
   "done_when": "A file that goes low over a clip is refused, and the cube still passes."
  },
  {
   "id": "B43",
   "order": 43,
   "phase": "A8",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B37",
    "B38",
    "B39",
    "B40",
    "B41",
    "B42",
    "B50"
   ],
   "read": [
    "README.md",
    "requirements.txt"
   ],
   "title": "Get ready to go public",
   "description": "Choose a licence that works with Printrun (GPL v3 or later) and check PySide6's terms. Rewrite the README for strangers: what it does, Mac only, how well tested, mains and heat warnings, no guarantee. Add how to report a problem or help. Search the files and the whole git history for personal details: email address, name in paths, USB serial number, logs, photos. Check that we may share the manual, firmware and model files we include or quote.",
   "done_when": "The owner has approved the licence, the README and the result of the personal-details search. Only the owner makes the repo public.",
   "note": "First look on 2026-12-17: commit addresses are already GitHub's private ones; the USB serial number or user name is in CONTEXT.md, ports.py, two tests, and the notes, checklist and scripts in printer/. If the history holds anything private, the owner decides between rewriting it and starting the public repo fresh. Also decide what to do with printer/cube_20mm.gcode, which holds this owner's old height, and fix the diary's pointer to commit 54c11ae if the history is not kept. REAL_PRINTER_ALLOWED: suggested to become only an off switch, as choosing the printer, the firmware check and the Stop test now guard it; the owner decides."
  },
  {
   "id": "B45",
   "order": 45,
   "phase": "A4",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B44"
   ],
   "read": [
    "vector3/paper_test.py",
    "vector3/levelling.py",
    "vector3/moves.py",
    "vector3/panels/paper_test.py"
   ],
   "title": "Add a \"Check the bed\" screen",
   "description": "For checking the bed by feel, mainly after levelling. Visit the four points in any order, nudge the bed up or down by 0.05 or 0.1 mm, see the live height compared with the last measured one, and measure a point again. The guided paper test stays the default. Heaters must be off. Do the pencil check once after each homing, not at every point. Always lower the bed before moving sideways, limit every step up near the nozzle, keep the safety floor, and stay at Y15 or more (metal clip). Home again if a reading looks wrong or the motors may have let go.",
   "done_when": "On the pretend printer, all four points can be visited in any order with one pencil check, and tests show the bed is lowered before each sideways move and never passes the floor. The owner has then tried it on the real printer after seeing the commands.",
   "note": "Idea from the original Eaglemoss calibration screen. Fewer pencil checks means less protection if the bed slips at the sticky spot (B18): the owner should agree to that before it is built. Decide how far to lower the bed between points."
  },
  {
   "id": "B46",
   "order": 46,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "printer/vector3_template_do_not_import.ini",
    "vector3/printjob.py",
    "vector3/filecheck.py",
    "vector3/panels/printing.py"
   ],
   "title": "Raise the bed while the nozzle heats",
   "description": "The nozzle reaches full heat with the bed at the bottom, then waits about 54 seconds while the bed climbs, and can ooze. Home first, raise the bed at F150 to about 15 mm from the nozzle while both heat, then make only the short final approach at F150 once hot. The printer lets its motors go after about 6 minutes without a move: if heating takes that long, home again before going on. While the bed climbs, say \"Raising the bed\" and about how long it takes, not \"Getting ready\".",
   "done_when": "On the pretend printer, the long climb happens while heating, a slow heat-up homes again, and the file check passes the new start. After the owner has seen the commands, a real print starts with a whole prime line and at most about 10 seconds between full heat and priming.",
   "note": "Built in the app (early_raise.py), so no new profile or slicing is needed; only files that start exactly like the profile are changed. Passes on the pretend printer. Left: the owner sees the commands, and one real print shows a whole prime line."
  },
  {
   "id": "B47",
   "order": 47,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/printjob.py",
    "vector3/gate.py",
    "vector3/filecheck.py",
    "printer/vector3_template_do_not_import.ini"
   ],
   "title": "Lower the bed fully when a print ends",
   "description": "The app should lower the bed 10 mm more at the end, but never does after a finished print: the M84 in the slicer end code lets the motors go, so the app no longer knows where the bed is and skips the move. The bed stays 5 mm below the top of the part. Send it to the bottom instead, after a finished or cancelled print, with the heaters already off. Keep the first 5 mm drop before the head moves away. After a fault or Stop, still move nothing.",
   "done_when": "On the pretend printer, finished and cancelled prints end with the heaters off, the bed at the bottom and the motors off, and Stop and faults move nothing. The owner has seen the commands and one real print has ended this way.",
   "note": "Built in printjob.py: heaters off, G28 Z, motors off; skipped if the part is within 3 mm of full height. Passes on the pretend printer. Left: the owner sees the commands, and one real print ends this way."
  },
  {
   "id": "B51",
   "order": 51,
   "phase": "A8",
   "size": "M",
   "status": "Backlog",
   "depends": [],
   "read": [
    "Open Vector 3.command",
    "vector3/app.py",
    "vector3/notify.py",
    "vector3/style.py"
   ],
   "title": "Make it a proper Mac app",
   "description": "Open Vector 3 from the Dock or Applications with its own icon and no Terminal window, and show notifications as \"Vector 3\". Keep the crash guard, the log folder and the one-app-at-a-time lock working. Python may still need installing in the first version; say so plainly if it is missing.",
   "done_when": "The app opens by double-clicking its icon with no Terminal window, a real notification shows the app's name, and the crash guard still turns the heat off if the app is killed (pretend printer).",
   "note": "Owner's go-ahead for the idea on 2026-12-17. Fit its look to the outcome of B55."
  },
  {
   "id": "B52",
   "order": 52,
   "phase": "A5",
   "size": "M",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/printjob.py",
    "vector3/panels/printing.py",
    "vector3/chosen.py"
   ],
   "title": "Keep a history of prints",
   "description": "Record each print by itself: file, printer, start, time taken, bed height used, temperatures and how it ended. Let the person add a note and photos, see the list and delete entries. It is kept only on this Mac, in the settings folder, and a fault in it must never disturb a print.",
   "done_when": "Finished, failed, stopped and cancelled prints each appear once with the right details, notes survive a restart, and a damaged history file does not stop the app or a print.",
   "note": "Where it goes in the app depends on B55."
  },
  {
   "id": "B53",
   "order": 53,
   "phase": "A5",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B52"
   ],
   "read": [
    "vector3/filecheck.py",
    "vector3/panels/filament.py",
    "vector3/panels/printing.py"
   ],
   "title": "Track the filament left on the spool",
   "description": "Keep a running estimate of what is left: the person enters the spool's size once, and each print and each loading takes its share off. Warn before a print that needs more than is left, without blocking it. Always call it an estimate, as the feeder can slip.",
   "done_when": "Finished and part-finished prints take off the right length, a print that needs more than is left gives a warning first, and the person can correct the amount.",
   "note": "The spool holds 100 g of 1.75 mm filament (manual, p5). A print was lost to a short spool on 2026-12-23, which this warning would have caught before it started. Where it goes in the app depends on B55."
  },
  {
   "id": "B54",
   "order": 54,
   "phase": "A4",
   "size": "M",
   "status": "Backlog",
   "depends": [],
   "read": [
    "docs/guide.md",
    "vector3/panels/guide.py"
   ],
   "title": "Help with a print that went wrong",
   "description": "Pick what the print looks like from a short list with pictures, such as stringing, not sticking, an unreadable bottom or gaps, and get one thing to try at a time, in order. Only suggest settings inside the app's limits. Say how well each tip is known, as the guide does.",
   "done_when": "Each listed problem leads to one clear first step and a next one if that did not help, and nothing suggests going past the heat limits or the app's bed height range.",
   "note": "Where it goes in the app depends on B55."
  },
  {
   "id": "B55",
   "order": 55,
   "phase": "A9",
   "size": "L",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/window.py",
    "vector3/style.py",
    "vector3/panels/setup.py"
   ],
   "title": "Redesign the app around one thing at a time",
   "description": "The owner finds the app crowded: every panel is on one long page, with a lot of text. Research good design for this kind of app, propose wireframes, and let the owner choose before anything is built. Cover first-time setup, the everyday print, bed care, filament, faults and cooling down. Stop, temperatures and danger messages must always be in view, and no safety step may be lost to make a screen simpler.",
   "done_when": "The owner has chosen a direction from wireframes, and the building work is split into tickets of its own.",
   "note": "Asked for by the owner on 2026-12-17. The research and wireframes are by \"Larry\", a UX research agent."
  },
  {
   "id": "B56",
   "order": 56,
   "phase": "A5",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/filecheck.py",
    "tests/test_filecheck.py",
    "docs/guide.md"
   ],
   "title": "Warn when a print needs supports and has none",
   "description": "PrusaSlicer's \"For support enforcers only\" setting makes no supports unless the person has painted some on, but looks as if supports are on. Warn before printing if the file says supports are on and holds none. Also warn if walls start in mid-air: compare each layer with the one below. Say what to choose in PrusaSlicer. A warning only, as small overhangs print well.",
   "done_when": "The Game Gear door file sliced without supports gives a warning that says what to change, the same door with supports does not, and the cube and Benchy files give no false warning.",
   "note": "A two-hour print was spoiled this way on 2026-12-17: the clips and curved edge were printed in mid-air."
  },
  {
   "id": "B57",
   "order": 57,
   "phase": "A5",
   "size": "L",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/printjob.py",
    "vector3/file_height.py",
    "vector3/early_raise.py",
    "vector3/filecheck.py",
    "printer/vector3_template_do_not_import.ini"
   ],
   "title": "The app does the start and end of every print",
   "description": "Today a file must start in exactly the Vector 3 way (home, bed height, slow climb, prime line), which only our PrusaSlicer settings write. Let the slicer's start and end G-code be empty, and have the app add its own start and end when it prints, so any slicer works with only the bed size, nozzle, filament and temperatures set. Files that already have our start keep working.",
   "done_when": "A file with empty start and end G-code prints on the pretend printer with the app's start and end, files sliced with today's settings still print the same, and the file check still refuses unsafe files."
  },
  {
   "id": "B58",
   "order": 58,
   "phase": "A5",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B57"
   ],
   "read": [
    "vector3/bed_height.py",
    "docs/guide.md"
   ],
   "title": "One-click \"Set up PrusaSlicer\"",
   "description": "A button that writes Vector 3 printer, print and PLA filament presets straight into PrusaSlicer's settings folder, with no importing, and updates them when the app's settings improve (telling the person to restart PrusaSlicer). With the person's OK, it moves old Vector copies (Vector Three, vector3_prusaslicer, the draft) to a backup folder. The guide's import and re-import steps go away.",
   "done_when": "On a Mac with PrusaSlicer, one click then a PrusaSlicer restart shows a Vector 3 printer that slices a cube the app accepts, and a changed template updates it without importing."
  },
  {
   "id": "B59",
   "order": 59,
   "phase": "A5",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B57"
   ],
   "read": [
    "docs/guide.md"
   ],
   "title": "Settings for other slicers (OrcaSlicer, Cura)",
   "description": "A short page in the app with the few settings to enter in other slicers (bed 140 x 135 with the glass starting at Y5, nozzle 0.4, filament 1.75, temperatures, empty start and end G-code), each with a copy button. One-click setup for them may come later.",
   "done_when": "Following the page, a cube sliced in OrcaSlicer and one in Cura are both accepted by the app and print on the pretend printer."
  },
  {
   "id": "B60",
   "order": 60,
   "phase": "A5",
   "size": "L",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/printjob.py",
    "vector3/safety.py",
    "vector3/gate.py",
    "vector3/panels/printing.py",
    "vector3/panels/filament.py"
   ],
   "title": "Pause a print to change the filament, then carry on",
   "description": "A Pause button stops at a safe point, draws the filament back, lowers the bed clear of the nozzle, and guides the person through taking the old filament out and feeding the new one in until it flows. Carry on returns to the same place and height. The safety checks keep running, and the nozzle turns off if nobody comes back in time, with the bed kept warm so the part stays stuck. The printer ignores everything while the hood is up, so first find out whether filament can be changed with it closed.",
   "done_when": "On the pretend printer, a paused print carries on with no line missed or printed twice, a forgotten pause turns the nozzle off, and Stop works throughout. On the real printer, the owner changes filament partway through a small cube and it finishes.",
   "note": "The Parts Tray Holder was lost at 38.1 of 59.9 mm on 2026-12-23, after nearly 10 hours: the spool ran low, and the feeder gripped new filament pushed in behind the old but nothing came out. So take the old piece out first, and check that plastic flows before carrying on."
  },
  {
   "id": "B61",
   "order": 61,
   "phase": "A5",
   "size": "L",
   "status": "Backlog",
   "depends": [
    "B60"
   ],
   "read": [
    "vector3/printjob.py",
    "vector3/early_raise.py",
    "vector3/file_height.py",
    "vector3/filecheck.py"
   ],
   "title": "Carry on with a print that was stopped",
   "description": "Remember how far each print got, so one that was cancelled, stopped or cut off can carry on from a chosen layer while the part is still stuck to the bed. The bed homes at the bottom, away from the nozzle, so homing should be possible with the part in place: check that the head and part cannot touch. Let the person choose an earlier layer if the last ones came out empty, and refuse if the part has been moved.",
   "done_when": "On the pretend printer, a print cut off partway carries on from the chosen layer without the nozzle touching the part. On the real printer, a small cube stopped halfway is finished and the join holds.",
   "note": "The join may show or be weak, and a part can come loose as the bed cools, so say so before starting."
  },
  {
   "id": "B62",
   "order": 62,
   "phase": "A4",
   "size": "L",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/panels/filament.py",
    "vector3/safety.py",
    "vector3/gate.py",
    "vector3/limits.toml",
    "docs/guide.md",
    "printer/NOTES.md"
   ],
   "title": "Clear a filament jam, as a guided maintenance job",
   "description": "A \"Clear a jam\" job for when filament will not load, unload or come out. It checks the feeder's spring screw, heats the nozzle hotter than for printing, pushes the stuck piece down and out with good filament behind it, then flushes until the colour runs clean and tests the flow at 190 C. Say early on not to yank the filament, as it can snap inside the head. It needs its own heat limit, for this job only, with its own time limit and cut-offs: the owner decides these.",
   "done_when": "On the pretend printer, a jam is cleared and flushed, and every fault or walking away turns the heat off. The higher limit cannot be used for printing. On the real printer, the owner runs it from start to finish.",
   "note": "Done by hand on 2026-12-23. Pulling back failed at 190 and 217 C and the filament snapped twice; pushing down cleared it at 220-234 C, set to 240. This nozzle settles about 8 C below its setting, which the normal heating check takes for a fault. Find out first whether the print head has a PTFE lining (see B20)."
  }
 ]
};
