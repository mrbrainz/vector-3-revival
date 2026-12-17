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
  "B34",
  "B35"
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
   "id": "B19",
   "order": 19,
   "phase": "A7",
   "size": "XS",
   "status": "Backlog",
   "depends": [
    "B17"
   ],
   "read": [
    "CONTEXT.md"
   ],
   "title": "Finish the PrusaSlicer profile",
   "description": "Use what the cube taught us: final height, brim setting, speeds and fan.",
   "done_when": "A fresh import slices the cube and passes the file check with no warnings.",
   "note": "From the first Benchy: use 5 bottom layers (3 let the infill show through), slow down small layers (the chimney got 4-5 s each), and set the nozzle 0.2 mm higher (height ladder test). The layers and speeds are in the profile; a full Benchy has still to prove them."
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
   "id": "B33",
   "order": 33,
   "phase": "A6",
   "size": "XS",
   "status": "Ready",
   "depends": [
    "B16"
   ],
   "read": [
    "vector3/panels/filament.py",
    "printer/NOTES.md"
   ],
   "title": "Put what we learned into the filament instructions",
   "description": "The app still says the feed motor is untested. Tell people to cut the end at a slant, straighten it, turn it while pushing until it goes in the whole way, and push gently from outside the lid for the first feeds.",
   "done_when": "The untested warning is gone and the steps match what worked."
  },
  {
   "id": "B36",
   "order": 36,
   "phase": "A5",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B35"
   ],
   "read": [
    "vector3/printjob.py",
    "vector3/filecheck.py",
    "vector3/bed_height.py"
   ],
   "title": "Use the current height for every print",
   "description": "PrusaSlicer keeps its own copy of the profile, so each height change needs a new import and slicing again. Instead, replace the height in the file's G92 Z line as the file is sent. Never change the file itself, and show the height before printing. The file check must run on exactly what is sent. If the line is missing, repeated or not in the expected form, change nothing and say so.",
   "done_when": "A file sliced at an old height prints at the current one, the screen says so, and odd files are left alone with a clear message.",
   "note": "Owner to confirm before starting. Prints from Pronterface would still use the height in the file."
  },
  {
   "id": "B37",
   "order": 37,
   "phase": "A4",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B36"
   ],
   "read": [
    "vector3/panels/paper_test.py",
    "vector3/panels/printing.py"
   ],
   "title": "Explain the slicing steps in the app",
   "description": "The owner did not know that a changed profile must be imported into PrusaSlicer again: the app says so only after saving a paper test, or when the two heights differ. Add a short \"From model to print\" guide that can always be opened: import the profile, slice, export, check, print, and what to do again after each kind of change. Say that changes made in PrusaSlicer do not come back to our profile, and not to use its Z offset (it can move the nozzle too low before the first line).",
   "done_when": "Someone new can go from a model to a checked file using only the app's guide, and it matches how B36 ended up working."
  },
  {
   "id": "B38",
   "order": 38,
   "phase": "A8",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B36"
   ],
   "read": [
    "vector3/bed_height.py",
    "vector3/gate.py",
    "printer/vector3_prusaslicer.ini"
   ],
   "title": "Keep each owner's settings out of the project",
   "description": "The app writes the measured height into the slicer profile inside the project, so every copy would start with this owner's 133.56 mm. Ship a profile with no measured height and keep the finished one in the person's settings folder. Review z_bottom (134.1) and the allowed range in limits.toml, which also come from one printer. Refuse to print until the height has been measured on that printer. Move this owner's settings across unchanged.",
   "done_when": "A new copy holds nobody's measurements, using the app changes no project files, and this owner's printer works as before."
  },
  {
   "id": "B39",
   "order": 39,
   "phase": "A8",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/ports.py",
    "vector3/panels/connection.py"
   ],
   "title": "Find any Vector 3, not only this one",
   "description": "ports.py knows the printer by one USB serial number, so nobody else's would be found. List likely USB ports, let the person choose, and remember it. Opening a port can restart whatever is on it, so never open one without asking. After connecting, check the start-up text and M115: if it is not a known Vector 3 firmware, say so and refuse heat and movement.",
   "done_when": "A pretend printer with another serial number can be chosen and is remembered, and an unknown device is refused. Nothing is opened without a click."
  },
  {
   "id": "B40",
   "order": 40,
   "phase": "A8",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B38",
    "B39"
   ],
   "read": [
    "vector3/window.py",
    "vector3/safety.py",
    "vector3/ports.py"
   ],
   "title": "First-time setup for a new owner",
   "description": "Everything is proven on one printer only; B14 was done by hand with help. Guide a new owner through it in order: what must be true before starting, connect, prove Stop and the crash guard on their own printer (cold first, then a short heat test), level, paper test, import the profile, load filament. Keep printing locked until the Stop test has passed on that printer, and allow stopping and coming back later.",
   "done_when": "On a fresh settings folder the pretend printer goes from nothing to ready to print, and heat for printing stays locked until the Stop test passes.",
   "note": "REAL_PRINTER_ALLOWED was this owner's decision for this printer. Decide what replaces it for others."
  },
  {
   "id": "B41",
   "order": 41,
   "phase": "A8",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B33"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/limits.toml"
   ],
   "title": "Make the wording fit any owner",
   "description": "Go through the on-screen text and the comments in the code and limits.toml. Remove remarks about this owner, ticket numbers and dates that mean nothing to others, and say how well each fact is known: from the manual, from the published firmware, or seen on one printer.",
   "done_when": "No on-screen text or setting assumes this owner's printer, filament or history."
  },
  {
   "id": "B42",
   "order": 42,
   "phase": "A8",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "CONTEXT.md",
    "README.md"
   ],
   "title": "Separate the general printer guide from our history",
   "description": "printer/ mixes facts useful to every owner with a diary of one repair. Write a short general guide (quirks, levelling, taping, filament loading, known faults) from NOTES.md, PRINTING_CHECKLIST.md and the facts in CONTEXT.md. Keep the diary apart and marked as one printer's history. Retire the old v3_*.py scripts or fence them off: some talk to the printer as soon as they start.",
   "done_when": "A new owner can read the guide without meeting our history, and no loose script can move or heat a printer by accident."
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
    "B42"
   ],
   "read": [
    "README.md",
    "requirements.txt"
   ],
   "title": "Get ready to go public",
   "description": "Choose a licence that works with Printrun (GPL v3 or later) and check PySide6's terms. Rewrite the README for strangers: what it does, Mac only, how well tested, mains and heat warnings, no guarantee. Add how to report a problem or help. Search the files and the whole git history for personal details: email address, name in paths, USB serial number, logs, photos. Check that we may share the manual, firmware and model files we include or quote.",
   "done_when": "The owner has approved the licence, the README and the result of the personal-details search. Only the owner makes the repo public.",
   "note": "First look on 2026-12-17: commit addresses are already GitHub's private ones; the USB serial number or user name is in CONTEXT.md, ports.py, two tests, and the notes, checklist and scripts in printer/. If the history holds anything private, the owner decides between rewriting it and starting the public repo fresh."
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
  }
 ]
};
