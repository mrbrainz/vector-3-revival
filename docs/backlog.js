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
  "B49"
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
   "id": "B44",
   "order": 44,
   "phase": "A4",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B35"
   ],
   "read": [
    "vector3/paper_test.py",
    "vector3/panels/paper_test.py",
    "tests/test_paper_test.py"
   ],
   "title": "Measure one point again in the paper test",
   "description": "If the four points disagree, the whole paper test has to be started again. On the review screen, offer to measure one point again, with the odd one out suggested first. Home all axes before it, then use the same pencil check and steps as now. The new reading replaces the old one, and the height and agreement are worked out again. The limits on how far points may differ stay as they are.",
   "done_when": "On the pretend printer, one bad point can be measured again and the height then saved. If the points still disagree, it cannot be saved. Stop, a raised hood and ending early work as in the full test.",
   "note": "Idea from the original Eaglemoss software, which lets you revisit any point."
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
   "status": "Backlog",
   "depends": [],
   "read": [
    "printer/vector3_prusaslicer.ini",
    "vector3/printjob.py",
    "vector3/filecheck.py",
    "vector3/panels/printing.py"
   ],
   "title": "Raise the bed while the nozzle heats",
   "description": "The nozzle reaches full heat with the bed at the bottom, then waits about 54 seconds while the bed climbs, and can ooze. Home first, raise the bed at F150 to about 15 mm from the nozzle while both heat, then make only the short final approach at F150 once hot. The printer lets its motors go after about 6 minutes without a move: if heating takes that long, home again before going on. While the bed climbs, say \"Raising the bed\" and about how long it takes, not \"Getting ready\".",
   "done_when": "On the pretend printer, the long climb happens while heating, a slow heat-up homes again, and the file check passes the new start. After the owner has seen the commands, a real print starts with a whole prime line and at most about 10 seconds between full heat and priming.",
   "note": "Measured in the logs of four prints on 2026-12-16 and 17. Oozing as the cause of the broken prime line is likely, not proven. A profile change must be imported into PrusaSlicer and files sliced again."
  },
  {
   "id": "B47",
   "order": 47,
   "phase": "A5",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/printjob.py",
    "vector3/gate.py",
    "vector3/filecheck.py",
    "printer/vector3_prusaslicer.ini"
   ],
   "title": "Lower the bed fully when a print ends",
   "description": "The app should lower the bed 10 mm more at the end, but never does after a finished print: the M84 in the slicer end code lets the motors go, so the app no longer knows where the bed is and skips the move. The bed stays 5 mm below the top of the part. Send it to the bottom instead, after a finished or cancelled print, with the heaters already off. Keep the first 5 mm drop before the head moves away. After a fault or Stop, still move nothing.",
   "done_when": "On the pretend printer, finished and cancelled prints end with the heaters off, the bed at the bottom and the motors off, and Stop and faults move nothing. The owner has seen the commands and one real print has ended this way.",
   "note": "Seen in the logs of four prints on 2026-12-16 and 17: no bed move was sent after the file ended. Prefer a fix in the app, so that files already sliced work too."
  },
  {
   "id": "B48",
   "order": 48,
   "phase": "A4",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/panels/printing.py",
    "vector3/window.py",
    "vector3/printjob.py"
   ],
   "title": "Say when the part can come off",
   "description": "After a print the app says to wait until the bed has cooled, but not when that is. Show the bed temperature against 30 C, then say the part can come off. Send a Mac notification then, and when a print finishes or fails. If the printer is disconnected or the bed reading is missing, say that the app cannot tell: never call it cool without a reading.",
   "done_when": "On the pretend printer, the countdown and each notification appear once at the right time, also with the window in the background, and losing the printer never shows the bed as cool.",
   "note": "In the one print logged for long enough (2026-12-17), the bed took 33 minutes to reach 30 C."
  },
  {
   "id": "B50",
   "order": 50,
   "phase": "A8",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B40",
    "B49"
   ],
   "read": [
    "vector3/levelling.py",
    "vector3/paper_test.py",
    "vector3/panels/setup.py"
   ],
   "title": "Level an unmeasured printer correctly",
   "description": "First-time setup levels the bed before the paper test, so a new owner levels to a guessed height and could be told to turn every knob by the same large amount. Measure roughly first, or level the corners to each other. Also, a height outside 129.1-135.1 is refused only at Save, after all four points: say so early, in plain words.",
   "done_when": "On pretend printers with true heights of 129.1 and 134.1, setup never asks for the same large turn on every knob, and an impossible height is explained at the first point."
  }
 ]
};
