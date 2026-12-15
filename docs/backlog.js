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
   "name": "Control page"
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
 "completed_ids": [],
 "activities": [
  {
   "id": "B01",
   "order": 1,
   "phase": "A1",
   "size": "S",
   "status": "Ready",
   "depends": [],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/NOTES.md",
    "../vector-3/vector3/PRINTING_CHECKLIST.md"
   ],
   "title": "Bring over the printer scripts, profile and notes",
   "description": "Copy the v3_*.py scripts, PrusaSlicer profile, NOTES.md and PRINTING_CHECKLIST.md into this repo. Leave out venvs, logs, photos, ref/ and the manual PDF (other people's work or bulk). Scan for personal details first. Choose which copy is the live one, so the notes do not split in two.",
   "done_when": "Files are in the repo, the old folder points here, and the README says how to set up Python."
  },
  {
   "id": "B02",
   "order": 2,
   "phase": "A1",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B01"
   ],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/v3_heat.py",
    "../vector-3/vector3/v3_session.py"
   ],
   "title": "Build a pretend printer for testing",
   "description": "A fake serial printer that copies the real one: reset and start banner on every connect, slow heating with overshoot, the B:2 first reading, silence while the hood is up then running what was queued, EC:1, G28 and end switches, M109/M190 blocking, resend requests and dropped connections.",
   "done_when": "Automated tests can trigger each behaviour on demand, with no printer attached."
  },
  {
   "id": "B03",
   "order": 3,
   "phase": "A2",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B02"
   ],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/v3_session.py"
   ],
   "title": "Connect to the printer through Printrun",
   "description": "Wrap Printrun's printcore in one class that owns the port: connect, wait for start, read temperatures, send, log every command and reply, disconnect. Pin the Printrun version. Check what printcore sends by itself when connecting, and whether this firmware accepts its line numbers and checksums.",
   "done_when": "Connects to the pretend printer, survives a reset and a dropped cable, and the log shows every byte sent."
  },
  {
   "id": "B04",
   "order": 4,
   "phase": "A2",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B03"
   ],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/v3_send.py",
    "../vector-3/vector3/v3_heat.py"
   ],
   "title": "Put one safety gate in front of every command",
   "description": "Everything sent, including print files, passes one check: temperature limits, a list of allowed commands, movement limits, and no heating or moves towards the nozzle before homing. Limits live in one config file.",
   "done_when": "Tests prove over-limit heat, flashing or saving commands and unhomed moves towards the nozzle are refused from every route."
  },
  {
   "id": "B05",
   "order": 5,
   "phase": "A2",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B03",
    "B04"
   ],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/v3_heat.py"
   ],
   "title": "Stop button and heater watchdog",
   "description": "Stop must turn heaters and motors off even while the printer is busy with M109, M190 or G28, which block new commands. Heat with M104/M140 and wait in the app instead. Try reopening the port, which resets the board, as a fallback. Cut heat on overshoot, no temperature rise, sensor dropout, error codes or lost replies. Cover the app crashing with heaters on.",
   "done_when": "Every fault on the pretend printer ends with heaters off or a clear \"switch off at the power switch\" warning. The time Stop takes is measured."
  },
  {
   "id": "B06",
   "order": 6,
   "phase": "A3",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B04"
   ],
   "read": [
    "CONTEXT.md"
   ],
   "title": "Local server and empty page",
   "description": "Small Python server and one page with live updates. Listen on 127.0.0.1 only and reject requests from other websites, since any open web page could otherwise try to reach it. Only one browser tab controls the printer at a time.",
   "done_when": "The page loads, shows live data from the pretend printer, and a request from another origin is refused."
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
    "CONTEXT.md"
   ],
   "title": "Connect button, temperatures and status",
   "description": "Find the port, show the 11-15 s wait, then nozzle and bed temperature, homed or not, and an always-visible Stop. If there is no reply, say \"check the hood is fully down\" first. Say so if Pronterface has the port.",
   "done_when": "Each state (disconnected, starting, ready, hood up, error) has a plain-language message, checked against the pretend printer."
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
   "description": "A .command file that starts the server and opens the page. Closing it turns heaters off first.",
   "done_when": "Double-clicking opens the working page; closing it with a heater on sends heat-off."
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
   "done_when": "Works on the pretend printer, and raising the bed is disabled until homed."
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
    "../vector-3/vector3/NOTES.md"
   ],
   "title": "Guided paper test",
   "description": "Walk through the front-left, front-right, back-middle and centre points in small steps with Loose, Drags and Stuck buttons. Save the measured true height and update the slicer start code (G92 Z134.1 today). Warn that files sliced earlier hold the old height.",
   "done_when": "A full run on the pretend printer saves a height, and the step size cannot push the bed far into the nozzle."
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
    "../vector-3/vector3/PRINTING_CHECKLIST.md"
   ],
   "title": "Guided filament loading and unloading",
   "description": "Heat to 190, feed 5 mm at a time with a \"Is plastic coming out?\" check, then heat off. Unload reverses it. Block feeding below a safe nozzle temperature. Poor flow means stop, not more heat. Filament goes through the lid guide with about 50 mm showing.",
   "done_when": "Load and unload complete on the pretend printer; feeding cold is refused; leaving the page mid-way turns heat off."
  },
  {
   "id": "B12",
   "order": 12,
   "phase": "A5",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B04"
   ],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/vector3_prusaslicer_draft.ini"
   ],
   "title": "Check a print file before printing",
   "description": "Read the G-code and show temperatures, size, time and filament. Refuse anything over the limits, off the bed or with unknown commands. Warn on an outdated G92 height, the old F350 start move, a missing 5 mm clear-off at the end, or no brim.",
   "done_when": "The current cube file passes; test files with each fault are refused or warned about in plain words."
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
    "CONTEXT.md"
   ],
   "title": "Print a file with progress",
   "description": "Send a checked file through printcore with progress, time left and temperatures. Take heating waits out of the firmware so Stop still works. Keep the Mac awake. Define cancel: heaters off, bed lowered clear, motors off. Decide whether Pause is safe on this printer before offering it.",
   "done_when": "The whole cube file prints on the pretend printer with resends and one cable drop; cancel works in every phase, including warm-up."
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
   "done_when": "Each step is confirmed by the owner and logged, and heaters are seen cooling after Stop."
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
   "done_when": "All four points drag evenly, the new height is saved and the cube file uses it."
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
    "B16"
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
    "../vector-3/vector3/NOTES.md"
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
    "B17"
   ],
   "read": [
    "CONTEXT.md",
    "../vector-3/vector3/NOTES.md"
   ],
   "title": "Decide whether to go hotter, and try ABS",
   "description": "Owner decision. The manual allows ABS at 240-260 C nozzle and 90-100 C bed; we have only tested to 198 C. The published firmware has its heater watch switched off, so the app watchdog matters. Needs a leak check, fume ventilation and small supervised steps.",
   "done_when": "The owner has decided. If yes, new limits are set and each step up is logged."
  }
 ]
};
