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
  "B12",
  "B21",
  "B22"
 ],
 "activities": [
  {
   "id": "B11",
   "order": 11,
   "phase": "A4",
   "size": "M",
   "status": "Ready",
   "depends": [
    "B07"
   ],
   "read": [
    "CONTEXT.md",
    "printer/PRINTING_CHECKLIST.md"
   ],
   "title": "Guided filament loading and unloading",
   "description": "Heat to 190, feed 5 mm at a time with a \"Is plastic coming out?\" check, then heat off. Unload reverses it. Block feeding below a safe nozzle temperature. Poor flow means stop, not more heat. Filament goes through the lid guide with about 50 mm showing.",
   "done_when": "Load and unload complete on the pretend printer; feeding cold is refused; leaving the step or closing the app mid-way turns heat off.",
   "note": "The gate already refuses feeding with the nozzle set below 170 C; this step must also check the actual temperature."
  },
  {
   "id": "B13",
   "order": 13,
   "phase": "A5",
   "size": "L",
   "status": "Ready",
   "depends": [
    "B05",
    "B07",
    "B12"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/link.py",
    "tests/test_link.py",
    "vector3/safety.py"
   ],
   "title": "Print a file with progress",
   "description": "Send a checked file through printcore with progress, time left and temperatures. Take heating waits out of the firmware so Stop still works. Keep the Mac awake. Define cancel: heaters off, bed lowered clear, motors off. Decide whether Pause is safe on this printer before offering it.",
   "done_when": "The whole cube file prints on the pretend printer with resends and one cable drop; cancel works in every phase, including warm-up.",
   "note": "If the line-number reset (M110) that starts a print is damaged, Printrun silently drops the first command of the file: check the reset worked, or start with a throwaway line. Printrun also hangs on the \"Hotendok\" error reply while printing. If the gate refuses a line mid-print, the print stops but heaters stay on: turn them off. Closing the Mac lid still sleeps the Mac with heaters on: warn about it. Stop already ends a print safely."
  },
  {
   "id": "B14",
   "order": 14,
   "phase": "A6",
   "size": "S",
   "status": "Backlog",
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
   "note": "Also check the real board accepts numbered lines with checksums, using harmless commands such as M105. Time Stop on the real board during homing and with the hood up, and confirm that reopening the port really turns the heaters off. The owner must first allow the real printer: REAL_PRINTER_ALLOWED in vector3/ports.py, and the test in tests/test_ports.py that expects it to be off. Check that the app notices Pronterface holding the port. Confirm that M114 only answers once a move has finished, and reports Z 120 after homing."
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
   "done_when": "Each step up is logged and the owner has decided. If yes, ABS is unlocked in limits.toml."
  },
  {
   "id": "B23",
   "order": 23,
   "phase": "A2",
   "size": "S",
   "status": "Ready",
   "depends": [
    "B05",
    "B06"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/safety.py",
    "vector3/guard.py",
    "tests/test_safety.py"
   ],
   "title": "Stop the app and crash guard sharing the port",
   "description": "If closing cannot turn the heaters off, the crash guard keeps trying the port for up to 10 minutes, but the app can reconnect meanwhile. The guard could then restart the printer while it is in use. Only one of them may use the port at a time, without ever leaving hot heaters unwatched. Also make a second connect() without close() safe: it starts a second watchdog. Also: heat counts as off once the command is sent, not once the printer confirms it, so if the cable drops at that moment the watchdog stays quiet while a heater may be on.",
   "done_when": "On the pretend printer, reconnecting or retrying after a failed close never has both using the port, and heaters still end up off if the app dies at any point in the handover. A heat-off that never arrives ends in Stop and the power-switch warning.",
   "note": "Found by reading the code while building B06; not seen happening."
  },
  {
   "id": "B24",
   "order": 24,
   "phase": "A4",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B10",
    "B11",
    "B13"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/worker.py",
    "vector3/panels/paper_test.py"
   ],
   "title": "Only one job on the printer at a time",
   "description": "While a paper test, filament change or print is going on, the other panels must not be able to heat, move or feed. Today the paper test only notices interference at its next answer. Stop must always still work.",
   "done_when": "During each of the three, every other heat, move or feed control is disabled and a job submitted anyway is refused; they come back however it ends."
  },
  {
   "id": "B25",
   "order": 25,
   "phase": "A3",
   "size": "XS",
   "status": "Ready",
   "depends": [
    "B10"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/app.py",
    "vector3/bed_height.py"
   ],
   "title": "Explain a damaged bed height file on screen",
   "description": "A damaged measured_height.toml stops the app from opening, which is the safe choice, but the reason only goes to logs/app.log. Show it in a message, with what to do.",
   "done_when": "Opening the app with a damaged height file shows a plain message naming the file and the fix, and nothing connects."
  },
  {
   "id": "B26",
   "order": 26,
   "phase": "A3",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B11",
    "B13",
    "B24"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/window.py",
    "vector3/panels/__init__.py"
   ],
   "title": "Give the app a maker / 3D printer look",
   "description": "Restyle the whole window with a maker workshop and 3D printing theme: colours, type, icons, panel and button styles, and an app icon. Keep the style in one place so new panels pick it up. Show the owner two or three looks to choose from before building one. Looks only: wording, layout logic and safety behaviour stay as they are.",
   "done_when": "The owner has picked a look and every panel and state uses it, in light and dark mode. Stop and the red warnings still stand out most, text stays easy to read, and all tests pass.",
   "note": "Asked for by the owner (2026-12-15). Comes after the panels are finished, so nothing is styled twice."
  }
 ]
};
