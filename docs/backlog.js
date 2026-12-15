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
  "B12"
 ],
 "activities": [
  {
   "id": "B06",
   "order": 6,
   "phase": "A3",
   "size": "M",
   "status": "Ready",
   "depends": [
    "B04"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/safety.py"
   ],
   "title": "App window",
   "description": "A PySide6 (Qt) window showing live data from the printer link. Printer work runs off the UI thread, so the window never freezes while the printer is busy. Only one copy of the app can run at a time. Closing the window turns heaters off first, and says so if it could not.",
   "done_when": "The window shows live data from the pretend printer, stays responsive during M109, a second copy refuses to start, and closing it with a heater on sends heat-off.",
   "note": "Owner chose Qt over a local web server (2026-12-15): one Mac, one printer, no server to protect. Includes choosing the material (PLA or ABS, ABS shown locked). Use safety.Supervisor, never PrinterLink alone. Its methods block, so call them off the UI thread; on_event arrives on background threads."
  },
  {
   "id": "B07",
   "order": 7,
   "phase": "A3",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B05",
    "B06"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/safety.py"
   ],
   "title": "Connect button, temperatures and status",
   "description": "Find the port, show the 11-15 s wait, then nozzle and bed temperature, homed or not, and an always-visible Stop. If there is no reply, say \"check the hood is fully down\" first. Say so if Pronterface has the port.",
   "done_when": "Each state (disconnected, starting, ready, hood up, error) has a plain-language message, checked against the pretend printer.",
   "note": "After Stop, nothing is sent until Supervisor.carry_on(). A failed Stop must show its power-switch warning until resolved."
  },
  {
   "id": "B08",
   "order": 8,
   "phase": "A3",
   "size": "XS",
   "status": "Backlog",
   "depends": [
    "B07"
   ],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/pronterface.command"
   ],
   "title": "Double-click launcher",
   "description": "A .command file that opens the app without typing anything. A proper Mac app with its own icon can come later if wanted.",
   "done_when": "Double-clicking opens the working app window."
  },
  {
   "id": "B09",
   "order": 9,
   "phase": "A4",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B07"
   ],
   "read": [
    "CONTEXT.md"
   ],
   "title": "Bed to bottom and motors off buttons",
   "description": "\"Bed to bottom\" sends G28 Z then M84. Offer slow moves by a set distance once homed, labelled \"lower bed\" and \"raise bed\", never +Z and -Z.",
   "done_when": "Works on the pretend printer, and raising the bed is disabled until homed.",
   "note": "Call Supervisor.expect_busy() before homing or long moves if heat is on."
  },
  {
   "id": "B10",
   "order": 10,
   "phase": "A4",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B09"
   ],
   "read": [
    "CONTEXT.md",
    "printer/NOTES.md"
   ],
   "title": "Guided paper test",
   "description": "Walk through the front-left, front-right, back-middle and centre points in small steps with Loose, Drags and Stuck buttons. Save the measured true height and update the slicer start code (G92 Z134.1 today). Warn that files sliced earlier hold the old height.",
   "done_when": "A full run on the pretend printer saves a height, and the step size cannot push the bed far into the nozzle.",
   "note": "The gate refuses raising the bed past z_floor and uses z_bottom from limits.toml, so measuring a lower bed needs a small, explicit allowance."
  },
  {
   "id": "B11",
   "order": 11,
   "phase": "A4",
   "size": "M",
   "status": "Backlog",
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
   "status": "Backlog",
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
    "B09"
   ],
   "read": [
    "CONTEXT.md"
   ],
   "title": "First real test: connect, bed to bottom, Stop",
   "description": "Owner beside the printer, hood down, bed clear. Test connect, hood-up message and bed to bottom cold, then Stop during a short, approved heat test.",
   "done_when": "Each step is confirmed by the owner and logged, and heaters are seen cooling after Stop.",
   "note": "Also check the real board accepts numbered lines with checksums, using harmless commands such as M105. Time Stop on the real board during homing and with the hood up, and confirm that reopening the port really turns the heaters off."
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
   "note": "When re-slicing, lower Z slowly before the first X/Y move in the start code: the published firmware caps every move at Z130, so from Z134.1 the first X/Y move may raise the bed about 4 mm at full Z speed."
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
   "done_when": "Orange plastic flows smoothly at 190 C with no leaks, or the problem is written up and heat is off."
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
   "id": "B21",
   "order": 21,
   "phase": "A5",
   "size": "XS",
   "status": "Ready",
   "depends": [
    "B12"
   ],
   "read": [
    "CONTEXT.md",
    "printer/vector3_prusaslicer_draft.ini",
    "vector3/filecheck.py"
   ],
   "title": "Slow the hidden bed move in the start code",
   "description": "After G92 Z134.1, the published firmware caps height at 130, so the first sideways move (G1 X2 Y2 F3000) would also raise the bed about 4 mm, fast. Bring the bed up slowly first in the slicer profile, and make the file check warn about files with the hidden fast move.",
   "done_when": "The profile start code raises the bed only at F150 or slower by the gate model, and the file check warns about the old start code.",
   "note": "From the published firmware, not confirmed on the real printer. The cube file must be sliced again before B17."
  },
  {
   "id": "B22",
   "order": 22,
   "phase": "A2",
   "size": "XS",
   "status": "Ready",
   "depends": [
    "B04"
   ],
   "read": [
    "CONTEXT.md",
    "vector3/gate.py",
    "tests/test_gate.py"
   ],
   "title": "Refuse too-tall prints in the safety gate",
   "description": "The gate caps heights above the limit without saying so, as the firmware does, so a too-tall file passes it. The file check refuses these, but the gate alone does not.",
   "done_when": "The gate refuses printing moves above the reachable height, and normal start and end moves still pass."
  }
 ]
};
