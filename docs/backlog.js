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
  "B21",
  "B22",
  "B23",
  "B24",
  "B25",
  "B26",
  "B27",
  "B28"
 ],
 "activities": [
  {
   "id": "B29",
   "order": 29,
   "phase": "A2",
   "size": "S",
   "status": "In progress",
   "depends": [
    "B23"
   ],
   "read": [
    "vector3/link.py",
    "vector3/fake_printer.py"
   ],
   "title": "Say nothing while the printer starts up",
   "description": "After Stop during homing the real board did not restart within 25 s, twice. The app was sending M105 every 4 s while it started, which holds it up. Wait for `start` in silence, as the old scripts and the crash guard do.",
   "done_when": "Nothing is sent before `start`, the pretend printer copies the hold-up, all tests pass, and Stop during homing reconnects on the real printer.",
   "note": "The app waits for `start` in silence; the pretend printer now copies the hold-up. Full suite 607 passed. Still to prove on the real printer, then close."
  },
  {
   "id": "B14",
   "order": 14,
   "phase": "A6",
   "size": "S",
   "status": "In progress",
   "depends": [
    "B05",
    "B09",
    "B23",
    "B24"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/ports.py"
   ],
   "title": "First real test: connect, bed to bottom, Stop",
   "description": "Owner beside the printer, hood down, bed clear. Test connect, hood-up message and bed to bottom cold, then Stop during a short, approved heat test.",
   "done_when": "Each step is confirmed by the owner and logged, and heaters are seen cooling after Stop.",
   "note": "2026-12-15: connect, hood-up message, bed to bottom (24 s) and the crash guard restarting the board all worked. Stop at 105 C was confirmed by the printer but gave a false alarm (B28), fixed and repeated: Stop at 52 C peaked at 84 C after 23 s, then cooled to 41 C in under 5 min with no alarm. [after_off] then raised to 60 C and 40 s. No temperatures are answered during homing. 2026-12-16, cold: Stop during homing halted the bed in about 1 s, but the board did not come back in two 25 s tries (B29); M114 answers only after a move and gives Z 120 after homing. Still to do: repeat Stop during homing with B29. Also check the real board accepts numbered lines with checksums, using harmless commands such as M105. Time Stop with the hood up, and confirm that reopening the port really turns the heaters off. The owner must first allow the real printer: REAL_PRINTER_ALLOWED in vector3/ports.py, and the test in tests/test_ports.py that expects it to be off. Check that the app notices Pronterface holding the port. Also check resend replies, and whether temperatures are answered during long moves."
  },
  {
   "id": "B15",
   "order": 15,
   "phase": "A6",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B10",
    "B14"
   ],
   "read": [
    "CONTEXT.md"
   ],
   "title": "Tape the bed and redo the paper test",
   "description": "Cover the bed with masking tape as the manual says (flat strips, no overlaps), then run the guided paper test and save the new height. Re-slice the cube with it.",
   "done_when": "All four points drag evenly, the new height is saved and the cube file uses it.",
   "note": "When re-slicing, lower Z slowly before the first X/Y move in the start code: the published firmware caps every move at Z130, so from Z134.1 the first X/Y move may raise the bed about 4 mm at full Z speed. Import the updated profile into PrusaSlicer first and turn the brim on. Replace tests/fixtures/cube_first_print.gcode with the new cube; its test should then expect no warnings."
  },
  {
   "id": "B16",
   "order": 16,
   "phase": "A6",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B11",
    "B14"
   ],
   "read": [
    "CONTEXT.md"
   ],
   "title": "Load filament for the first time",
   "description": "First test of the feed motor. The orange Eaglemoss filament is very likely PLA (the manual says so) but it bends and goes white, so flow at 190 C is the final check. Look for plastic leaking round the nozzle at this first warm-up.",
   "done_when": "Orange plastic flows smoothly at 190 C with no leaks, or the problem is written up and heat is off.",
   "note": "Feed direction, distance, the 60 mm/min speed and the 100 mm limit in panels/filament.py are guesses: check them here, and correct the on-screen instructions."
  },
  {
   "id": "B17",
   "order": 17,
   "phase": "A6",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B13",
    "B15",
    "B16",
    "B21"
   ],
   "read": [
    "CONTEXT.md"
   ],
   "title": "Print the 20 mm cube",
   "description": "First real print, about 37 minutes, watched throughout. Measure the cube afterwards.",
   "done_when": "The cube finishes, heaters go off by themselves, and its measured X, Y and Z sizes are noted."
  },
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
   "description": "Use what the cube taught us: final height, brim setting, speeds and fan. Drop \"draft\" from the name.",
   "done_when": "A fresh import slices the cube and passes the file check with no warnings."
  },
  {
   "id": "B20",
   "order": 20,
   "phase": "A7",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B14",
    "B17"
   ],
   "read": [
    "CONTEXT.md",
    "printer/NOTES.md"
   ],
   "title": "Test hotter, then unlock ABS",
   "description": "The manual allows ABS at 240-260 C nozzle and 90-100 C bed; we have only tested to 198 C. Before going hotter: check for nozzle leaks, find out whether the print head has a PTFE liner (it can give off harmful fumes from about 240-250 C), arrange ventilation, and have Stop and the watchdog proven. Then small supervised steps. The published firmware has its own heater watch switched off.",
   "done_when": "Each step up is logged and the owner has decided. If yes, ABS is unlocked in limits.toml.",
   "note": "[after_off] highest = 225 in limits.toml suits PLA only: ABS needs its own number."
  }
 ]
};
