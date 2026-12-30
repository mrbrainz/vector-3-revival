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
  "B102",
  "B103",
  "B104",
  "B105",
  "B106",
  "B107",
  "B108",
  "B109",
  "B11",
  "B110",
  "B111",
  "B114",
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
  "B46",
  "B47",
  "B48",
  "B49",
  "B50",
  "B52",
  "B53",
  "B54",
  "B55",
  "B56",
  "B57",
  "B58",
  "B63",
  "B64",
  "B65",
  "B66",
  "B67",
  "B68",
  "B69",
  "B71",
  "B72",
  "B73",
  "B74",
  "B75",
  "B76",
  "B77",
  "B78",
  "B79",
  "B80",
  "B81",
  "B82",
  "B84",
  "B85",
  "B86",
  "B89",
  "B90",
  "B91",
  "B92",
  "B93",
  "B94",
  "B95",
  "B96",
  "B97",
  "B99"
 ],
 "activities": [
  {
   "id": "B120",
   "order": 100.9,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/cooling.py",
    "vector3/worker.py",
    "vector3/panels/filament.py",
    "vector3/panels/paper_test.py",
    "vector3/panels/guide.py"
   ],
   "title": "Take out the extra waiting: the app goes by the temperature reading alone",
   "description": "B104 to B107 made the app wait a fixed time as well (about 11 to 12 minutes for the nozzle, and a time for the bed), in case a sensor is stuck. That was never seen on the owner's printer, where the nozzle is under 50 °C after 7 to 9 minutes. The owner decided on 2026-12-30: take it out.",
   "done_when": "Hands may go in as soon as fresh, believable readings show the nozzle under 50 °C, and a part may come off when nozzle and bed read as cool as they had to before B104. No page or notification names or waits for a fixed number of minutes for this any more. What stays: nothing says \"Lift the hood\" without a fresh reading (cable out, just after connecting), the limit of 50 °C, every heat limit, STOP, the watchdog and the crash guard. No safety file changes and what is sent stays the same. Simpler code, not a switch: the timing code and its tests go.",
   "note": "Owner in chat, 2026-12-30: \"Take it out\". Told that a stuck sensor could then fool the app. Curly builds, Moe tests in proportion: the related tests and one full run, no search for new faults."
  },
  {
   "id": "B121",
   "order": 100.95,
   "phase": "A5",
   "size": "M",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/window.py",
    "vector3/places.py",
    "vector3/panels/connection.py",
    "vector3/chosen.py",
    "vector3/app.py"
   ],
   "title": "Settings, with \"Automatically connect to the printer on startup if detected\"",
   "description": "The owner asked on 2026-12-30: \"Can you add a settings menu, please. Settings that don't often change can go in here. I want an option in here for 'automatically connect to the printer on startup if detected'\".",
   "done_when": "Settings opens from the Mac menu (Vector 3, Settings..., Command-comma) and from a place that is easy to find in the window. It has the option \"Automatically connect to the printer on startup if detected\", off until the person turns it on, and remembered. When on, and the printer they chose before is plugged in as the app opens, the app connects just as if they had pressed \"Connect to the real printer\": the same checks and commands, no heat, no move, no print. Another or an unknown printer, or none: the app opens as today, without an error. Things that seldom change and are elsewhere now move here if Larry says so; nothing needed for daily work or safety is hidden here. No heat limit can be changed here.",
   "note": "Larry: look, words, and which existing settings move here. Groucho builds, Shemp tests in proportion."
  },
  {
   "id": "B122",
   "order": 100.96000000000001,
   "phase": "A8",
   "size": "M",
   "status": "In progress",
   "depends": [
    "B121"
   ],
   "read": [
    "tools/make_mac_app.py",
    "vector3/safety.py",
    "vector3/guard.py"
   ],
   "title": "A Mac download that simply works",
   "description": "A disk image, Vector 3.dmg: open it, drag Vector 3 to Applications, done. Python and all it needs are inside; no Terminal, no project folder.",
   "done_when": "Works on a Mac account without Python, Homebrew or the project, with the pretend printer. Logs go to the person's own folder. The crash guard starts from inside it and turns the heat off when the app is killed. Settings, Stop test and bed height of an earlier user are still there; the name local.vector3 stays. Licences included. One command makes it. The README shows the first opening (Open Anyway) with pictures.",
   "note": "THE OWNER SAID YES to the downloads on 2026-12-30 (\"Yes to both\"): Python 3.12.16 from github.com/astral-sh/python-build-standalone (Apple and Intel, about 23 MB each); PySide6 Essentials 116 MB, Printrun, pyobjc-core and pyserial from pypi.org, for both kinds of Mac. Nothing else without asking. Zeppo: first the proof that the crash guard starts and turns the heat off from inside; if safety.py must change, back to Harpo with the exact lines. Plan: B122-plan-zeppo.md. Later for the owner: a second user account, macOS 26 or later only? Not given to anybody before B43. Done when: install-and-platforms-larry.md."
  },
  {
   "id": "B123",
   "order": 100.97,
   "phase": "A8",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B121"
   ],
   "read": [
    "tools/make_mac_app.py"
   ],
   "title": "A button in Settings that puts the app in Applications",
   "description": "For who has the project folder: a card in Settings, only if the app was not opened by its icon, that makes Vector 3.app in ~/Applications.",
   "done_when": "It uses make_mac_app.make(). Another Vector 3.app is left alone and the page says so. Not during a print or with heat on. The packed app of B122 never shows it.",
   "note": "After B121. No safety file. Asked by the owner in Larry's chat on 2026-12-30: \"Can you ensure there's ways for users to do this Application install for users that download the release from Github. Also - can we make it cross-platform?\" Full text and done when: install-and-platforms-larry.md in the shared notes folder."
  },
  {
   "id": "B124",
   "order": 100.98,
   "phase": "A8",
   "size": "M",
   "status": "In progress",
   "depends": [
    "B121"
   ],
   "read": [
    "vector3/ports.py",
    "vector3/safety.py",
    "vector3/guard.py"
   ],
   "title": "Ready for other computers",
   "description": "ports.is_real() only knows Mac port names, so on Linux a real printer would count as a pretend one, without the Stop test. Harmless on the owner's Mac. All that differs between computers goes into one place.",
   "done_when": "Every port is real unless it is the pretend printer that this app itself started, with tests for /dev/ttyUSB0, /dev/ttyACM0 and COM3. On anything but a Mac the app offers practice only. On the Mac nothing changes and what is sent stays the same.",
   "note": "THE OWNER SAID YES on 2026-12-30 (\"Yes to both\") to changing ports.py, safety.py and guard.py for this: every port is real, unless it is the pretend printer that this app itself started. On the Mac what is sent stays the same. Groucho builds, Shemp tests. Full text: install-and-platforms-larry.md."
  },
  {
   "id": "B125",
   "order": 100.99000000000001,
   "phase": "A8",
   "size": "L",
   "status": "Blocked",
   "depends": [
    "B124"
   ],
   "read": [
    "vector3/safety.py",
    "vector3/guard.py"
   ],
   "title": "Windows",
   "description": "Needs its own way for the crash guard, the locks and the pretend printer, and an installer.",
   "done_when": "All tests pass on Windows. In a VM: installing, opening, the pages, practice and the crash guard with the pretend printer; with the USB cable passed on and no heat, whether the printer is found and restarts when the port is closed and opened. The real printer stays locked on Windows until somebody has passed the whole Stop test on a real computer with it, not in a VM: a VM that stops takes the app and its crash guard down together. Until then practice only, and the README says so. The plan says which kinds of processor the installer is for (ARM, or the usual kind), and how the other is tested.",
   "note": "The owner can try it in a VM (\"I can in VMs\", Larry's chat, 2026-12-30), without heat. Starts after B124. Asked by the owner in Larry's chat on 2026-12-30: \"Can you ensure there's ways for users to do this Application install for users that download the release from Github. Also - can we make it cross-platform?\" Full text and done when: install-and-platforms-larry.md in the shared notes folder."
  },
  {
   "id": "B126",
   "order": 101,
   "phase": "A8",
   "size": "M",
   "status": "Blocked",
   "depends": [
    "B124"
   ],
   "read": [
    "vector3/ports.py",
    "vector3/safety.py"
   ],
   "title": "Linux",
   "description": "Most of the Mac code works. To do: port names, who may use the port, notifications, keeping awake, a package.",
   "done_when": "All tests pass on Linux. In a VM: installing, opening, the pages, practice and the crash guard with the pretend printer; with the USB cable passed on and no heat, whether the printer is found and restarts when the port is closed and opened. The real printer stays locked on Linux until somebody has passed the whole Stop test on a real computer with it, not in a VM: a VM that stops takes the app and its crash guard down together. Until then practice only, and the README says so.",
   "note": "The owner can try it in a VM (\"I can in VMs\", Larry's chat, 2026-12-30), without heat. Starts after B125. Asked by the owner in Larry's chat on 2026-12-30: \"Can you ensure there's ways for users to do this Application install for users that download the release from Github. Also - can we make it cross-platform?\" Full text and done when: install-and-platforms-larry.md in the shared notes folder."
  },
  {
   "id": "B51",
   "order": 103,
   "phase": "A8",
   "size": "M",
   "status": "Blocked",
   "depends": [
    "B63",
    "B64",
    "B65",
    "B66",
    "B67",
    "B68",
    "B69",
    "B75"
   ],
   "read": [
    "Open Vector 3.command",
    "vector3/app.py",
    "vector3/notify.py",
    "vector3/style.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Make it a proper Mac app",
   "description": "Open Vector 3 from the Dock or Applications with its own icon and no Terminal window, and show notifications as \"Vector 3\". Keep the crash guard, the log folder and the one-app-at-a-time lock working. Python may still need installing in the first version; say so plainly if it is missing.",
   "done_when": "The app opens by double-clicking its icon with no Terminal window, a real notification shows the app's name, and the crash guard still turns the heat off if the app is killed (pretend printer). If the app cannot start for any reason, for example because its logs folder cannot be made, the person sees a message saying so.",
   "note": "In ~/Applications since 2026-12-30; the owner opened it by double-click, with its own icon and no Terminal (\"Yes, it opened\"). Only missing: one notification seen, at the end of their next print or loading."
  },
  {
   "id": "B100",
   "order": 104,
   "phase": "A4",
   "size": "S",
   "status": "In progress",
   "depends": [
    "B90",
    "B92"
   ],
   "read": [
    "B62-plan-zeppo.md in the shared notes folder",
    "vector3/limits.toml",
    "vector3/gate.py",
    "vector3/safety.py"
   ],
   "title": "Clear a jam: the permission to heat to 225, for this job only",
   "description": "Ticket B62a of the plan. A [jam] part in limits.toml; gate.py lets the nozzle go up to 225 only while the job runs, refuses bed heat, and allows only filament moves; safety.py starts and ends the job, its 12 minutes and its two stricter rules (5 C more every 30 s below 200; more than 10 below for 20 s). No page.",
   "done_when": "A file with more than 210 for PLA is still refused, also while the job is open. No Stop test, no heat. Stop, closing, a lost cable, the time limit and a crash each turn the heat off and end the permission. No existing number or rule gets weaker. Nothing above 225 can be set.",
   "note": "THE OWNER SAID YES on 2026-12-29 (\"Yes, for jams\"): 225 to clear a jam, PLA too, at most 12 minutes at a time; heat off after 2 minutes without a press; two tries. Built by Zeppo (93462b9b), PASSED by Shemp on 2026-12-30, fits on f74eb08. Joined together with B101, after the owner has seen the commands of the job."
  },
  {
   "id": "B101",
   "order": 105,
   "phase": "A4",
   "size": "S",
   "status": "In progress",
   "depends": [
    "B100"
   ],
   "read": [
    "B62-plan-zeppo.md in the shared notes folder",
    "vector3/fake_printer.py"
   ],
   "title": "Clear a jam: the job itself, without a page",
   "description": "Ticket B62b of the plan. jam.py with the steps and pushes, and a pretend jam in fake_printer.py: nothing comes out until it is hot enough and pushed.",
   "done_when": "A pretend jam is cleared and flushed, and every fault, and 2 minutes without a press, turns the heat off. After two tries the job stops.",
   "note": "Built by Zeppo (4a320037). PASSED by Shemp as a patch on 2026-12-30: at most 225, 12 minutes for every heating in the job, 2 minutes without a press. The command list (B101-commands.md, 6318c369) is checked row by row and ready for the owner in the morning. Not joined before the owner's yes. For the owner: may closing the app set the count of tries back to 0?"
  },
  {
   "id": "B62",
   "order": 106,
   "phase": "A4",
   "size": "L",
   "status": "In progress",
   "depends": [
    "B69",
    "B101"
   ],
   "read": [
    "B62-plan-zeppo.md in the shared notes folder",
    "vector3/panels/filament.py",
    "vector3/safety.py",
    "vector3/gate.py",
    "vector3/limits.toml",
    "docs/guide.md",
    "printer/NOTES.md"
   ],
   "title": "Clear a filament jam, as a guided job: the page and the ways in",
   "description": "A \"Clear a jam\" job for when filament will not load, unload or come out. It checks the feeder's spring screw, heats the nozzle hotter than for printing, pushes the stuck piece down and out with good filament behind it, then flushes until the colour runs clean and tests the flow at 190 C. Say early on not to yank the filament, as it can snap inside the head. It needs its own heat limit, for this job only, with its own time limit and cut-offs: the owner decides these.",
   "done_when": "On the pretend printer, a jam is cleared and flushed, and every fault or walking away turns the heat off. The higher limit cannot be used for printing. On the real printer, the owner runs it from start to finish. \"What went wrong?\" sends people with a jam to this job, instead of saying the app cannot clear one. The page says beforehand that the heat goes off by itself after 12 minutes at the latest, and nothing goes above 225. Taken along, from Larry: the message about the crash guard reads \"The app's crash guard had stopped, so the app stopped the print. The guard turns the heaters off if the app stops working, so the app does not heat without it.\" For the tester, from Larry: \"I don't know\", then every kind of end, then close the app and open it again: ABS is never chosen by itself, and PLA always asks first. Once B96's counting part is joined, the pushes of the jam job count as used filament too (recorder.used(), at most about 116 mm a try), once and never twice. The card \"Look at the feeder while it is cold\" waits as in B107.",
   "note": "Page by Curly. v3 with B100 and B101 (b6bcdcbe) PASSED by Shemp as a patch on 2026-12-30: 6 whole runs sent only commands on the owner's list, no fault found in any fault, STOP, disk or closing trial. Curly moves it over to B106's words and the 12 minutes, then Shemp looks again. Never ABS chosen by itself after \"I don't know\". NOT joined before the owner's yes to the commands (B101-commands.md). The step to 240 is NOT allowed (the lining is unknown). Not known: whether 225 clears a real jam. v5 (8e751536, on 18fdf53) PASSED by Shemp too. Waits for the owner's yes to the commands."
  },
  {
   "id": "B20",
   "order": 107,
   "phase": "A7",
   "size": "S",
   "status": "In progress",
   "depends": [
    "B14",
    "B17",
    "B34",
    "B90",
    "B96"
   ],
   "read": [
    "CONTEXT.md",
    "printer/NOTES.md"
   ],
   "title": "ABS everywhere else in the app, and the first hot tests",
   "description": "ABS is unlocked with B90. What is left: the app remembers which plastic was last in the nozzle, also after closing, and asks before PLA is chosen after ABS (today it forgets, and ABS left in the nozzle can cause a jam at PLA heat). A guided change from ABS to PLA and back. Cooling times for ABS in Past prints. The PrusaSlicer settings, \"What went wrong?\" and Set up also cover ABS. And the first hot tests on the real printer, by the owner, in small steps: nozzle, bed, feeding, a small cube. Zeppo splits it into tickets of size S (B20-plan-zeppo.md in the shared notes folder). First of all, before the owner buys ABS: one try to 225 from cold, with no filament in the printer, which stays with the owner. Zeppo checks the steps in the app first (Larry's list of 2026-12-29), and the try must not count as loading anywhere (B53).",
   "done_when": "After closing and opening the app, choosing PLA after ABS asks first and says what to do. Every page that speaks of a plastic is right for ABS too. The owner has done the first hot tests, and each step is logged.",
   "note": "THE OWNER WANTS ABS (2026-12-29: \"I want ABS added in. The printer supports it. Enable it and remove the disabled notices\"). Zeppo: research and a plan first (B20-plan-zeppo.md in the shared notes folder), no code. Not a single switch: [after_off] highest = 225 suits PLA only and would give a false alarm after Stop at ABS heat, so safety.py or limits.toml need an ABS number. Still open, from the owner's own conditions of 2026-12-15: PTFE lining (printer off and cold), a nozzle that does not leak, an aired room, and hotter tests in small supervised steps. The hottest so far is 234 C, for the jam on 2026-12-23. The owner says yes to the exact limits before anything is unlocked. Later on 2026-12-29 the owner decided to unlock ABS without waiting for the lining to be known: that is B90. What Zeppo finds out about the lining is still passed on to them. Grams and the plastic in Past prints are in B96 now. Larry, 2026-12-29: the rest waits for the owner's heat try to 225. If the nozzle cannot do it, presets, tips and grams for ABS are not needed. The owner, 2026-12-29: \"I dont have any ABS filament here to test. So you need to build it without a live filament test for now\". So no ticket waits for a print with real ABS; the app and the guide say that ABS has never been tried on this printer. The heat try to 225 needs no filament. Larry, 2026-12-30: the rest moves up only if the owner's heat try reaches 225. If it does not, ask Larry before anybody builds more for ABS."
  },
  {
   "id": "B88",
   "order": 108,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "B60-plan-zeppo.md in the shared notes folder",
    "vector3/printjob.py",
    "vector3/gate.py"
   ],
   "title": "Pause a print, first part: where it may pause, and the command lists",
   "description": "Part B60a of the plan: a new module pause.py that finds the places where a print may pause, picks the parking place with the most room, and makes the lists of commands to pause, take filament out, cool down, come back, push filament in and carry on. It talks to no printer and has no clock.",
   "done_when": "From many stopping points in several of the project's print files, the safety gate passes every command, and place, height, filament count, fan, speed and heat settings end exactly as before the pause. It gives no stopping point before the second layer, after the last plastic, or where the bed cannot go 25 mm lower, and says why.",
   "note": "Built by Zeppo. Shemp passed round 2 (f36c8b3b) on 2026-12-29: everything comes back exactly after a pause, 60 times in one print. Zeppo commits it in the Zeppo copy; joined after Moe's full run on fd48742. Larry judges it with B60."
  },
  {
   "id": "B60",
   "order": 109,
   "phase": "A5",
   "size": "L",
   "status": "In progress",
   "depends": [
    "B69",
    "B57",
    "B81",
    "B88",
    "B104"
   ],
   "read": [
    "vector3/printjob.py",
    "vector3/safety.py",
    "vector3/gate.py",
    "vector3/panels/printing.py",
    "vector3/panels/filament.py",
    "B60-plan-zeppo.md in the shared notes folder"
   ],
   "title": "Pause a print to change the filament, then carry on",
   "description": "A Pause button stops at a safe point, draws the filament back, lowers the bed clear of the nozzle, and guides the person through taking the old filament out and feeding the new one in until it flows. Carry on returns to the same place and height. The safety checks keep running, and the nozzle turns off if nobody comes back in time, with the bed kept warm so the part stays stuck. The printer ignores everything while the hood is up, so first find out whether filament can be changed with it closed.",
   "done_when": "On the pretend printer, a paused print carries on with no line missed or printed twice, a forgotten pause turns the nozzle off, and Stop works throughout. On the real printer, the owner changes filament partway through a small cube and it finishes. A pause, or a wait for heat in the middle of a print, does not make the time left jump up and then drop back. When a new spool goes in during a pause, the count goes on with the new spool. (Moved here from B53.)",
   "note": "Program v8 (d402b392) PASSED by Shemp as a patch on 2026-12-30: 84 of 84 sensor faults, 42 random prints, 40 random STOPs and cancels, killed app: all right; 1219 related tests. NOT joined before the owner's yes to B60-commands.md (checked against what was sent). Still to do: the new spool's amount (Zeppo, B60-new-spool-zeppo.md, words by Larry), the pages (Curly), which wait for the owner's cold test. Measure once on the real printer, hood down, before the first real use: how the nozzle cools with the fan on over a warm bed; with a broken sensor the 11 minutes could be too short there. PLA only. The new spool's amount (B60-spool-2.patch, 76933896, on top of v8) PASSED by Shemp too; joined only together with B60."
  },
  {
   "id": "B83",
   "order": 110,
   "phase": "A5",
   "size": "XS",
   "status": "Blocked",
   "depends": [
    "B82"
   ],
   "read": [
    "groucho-B82-note.md in the shared notes folder"
   ],
   "title": "Check the time left on the next long real print",
   "description": "The rule of B82 was made with the owner's older prints, so their next long print is the first fair test. Run the same comparison on its log, reading only.",
   "done_when": "From 10% on, the time shown was within about 15% of what was really left in a print of an hour or more made after B82. If not, Larry decides what changes.",
   "note": "Waits for the owner's next long print with B82 in their app. Then Groucho or a tester compares; nothing for the owner to do but print."
  },
  {
   "id": "B31",
   "order": 111,
   "phase": "A6",
   "size": "S",
   "status": "Blocked",
   "depends": [],
   "read": [
    "vector3/filecheck.py",
    "vector3/limits.toml"
   ],
   "title": "Keep prints off the metal clip",
   "description": "A metal clip stands above the glass at the front centre of the bed. The file check does not know about it, so a wide part could send the nozzle into it. Have the owner measure how far it reaches, then refuse files that go low over it. Check the two small black clips at the back too.",
   "done_when": "A file that goes low over a clip is refused, and the cube still passes.",
   "note": "Waiting for the owner to measure, power off and cold: how far the front clip reaches in from the front edge of the glass, how wide it is and where, and how far it stands above the glass; the same for the two black clips at the back. Then the check can be built. Until then the owner has accepted the risk (diary, 2026-12-18)."
  },
  {
   "id": "B18",
   "order": 112,
   "phase": "A6",
   "size": "S",
   "status": "Blocked",
   "depends": [],
   "read": [
    "CONTEXT.md",
    "printer/NOTES.md"
   ],
   "title": "Fix the Z jump at the low sticky spot",
   "description": "The bed still jumps at one low height on the way up. Find whether it is the rod, a guide or something catching. A jump during a print would ruin the height.",
   "done_when": "Five slow full-height trips with no jump, and the height repeats afterwards.",
   "note": "Waiting for the owner, at the printer with the heat off: look for what the bed catches on at the low sticky height, then approve five slow full-height trips. Moving at F150 gets past it for now."
  },
  {
   "id": "B61",
   "order": 113,
   "phase": "A5",
   "size": "L",
   "status": "Backlog",
   "depends": [
    "B57",
    "B60",
    "B110"
   ],
   "read": [
    "vector3/printjob.py",
    "vector3/early_raise.py",
    "vector3/file_height.py",
    "vector3/filecheck.py"
   ],
   "title": "Carry on with a print that was stopped",
   "description": "Remember how far each print got, so one that was cancelled, stopped or cut off can carry on from a chosen layer while the part is still stuck to the bed. The bed homes at the bottom, away from the nozzle, so homing should be possible with the part in place: check that the head and part cannot touch. Let the person choose an earlier layer if the last ones came out empty, and refuse if the part has been moved.",
   "done_when": "On the pretend printer, a print cut off partway carries on from the chosen layer without the nozzle touching the part. On the real printer, a small cube stopped halfway is finished and the join holds. Before anything moves, the person is always asked whether this is the part on the bed, and how high it is, also when the app is sure: after a stuck or refusing disk the app may still remember the print before.",
   "note": "The join may show or be weak, and a part can come loose as the bed cools, so say so before starting. Plan by Zeppo: B61-plan-zeppo.md. In three parts: B110 (B61a, remembering), the job (needs B60 joined), the cards (need the owner's cold trial: does a part still hold on to the bed once it is cold?)."
  },
  {
   "id": "B59",
   "order": 114,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [
    "B57"
   ],
   "read": [
    "docs/guide.md"
   ],
   "title": "Settings for other slicers (OrcaSlicer, Cura)",
   "description": "A short page in the app with the few settings to enter in other slicers (bed 140 x 135 with the glass starting at Y5, nozzle 0.4, filament 1.75, temperatures, empty start and end G-code). One-click setup for them may come later.",
   "done_when": "Following the page, a cube sliced in OrcaSlicer and one in Cura are both accepted by the app and print on the pretend printer.",
   "note": "Page built by Groucho, v3 (3931112e) with Larry's changes, with Shemp (v2 had passed). NOT joined, even after a pass: Larry wants it to stay out of the app until a cube from the real OrcaSlicer and the real Cura was tried. Neither is on this Mac, and nothing was installed. For the owner: install one of the two, or shall this wait? Larry said yes to look and words of v3, and dropped the copy buttons, as the values are only a few characters long."
  },
  {
   "id": "B43",
   "order": 115,
   "phase": "A8",
   "size": "S",
   "status": "Blocked",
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
   "note": "Waiting for the owner. Drafted, uncommitted, in the public copy: GPL v3 or later (LICENSE), the README, and a made-up USB serial number. That copy's ticket says its search found no user name, email or home folder path; the real serial number is still in older commits. To decide: the licence and README, keep the history or start fresh, REAL_PRINTER_ALLOWED, and printer/cube_20mm.gcode (it holds this owner's old height). The README's list of finished prints is out of date."
  },
  {
   "id": "B45",
   "order": 116,
   "phase": "A4",
   "size": "M",
   "status": "Blocked",
   "depends": [
    "B44",
    "B68"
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
   "note": "Waiting for the owner: is this still wanted? If yes, they must first agree to fewer pencil checks, which means less protection if the bed slips at the sticky spot (B18). Idea from the original Eaglemoss calibration screen. Still to decide: how far to lower the bed between points."
  },
  {
   "id": "B98",
   "order": 117,
   "phase": "A2",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B66"
   ],
   "read": [
    "../vector-3/team/reports/B66_pages.md",
    "vector3/safety.py"
   ],
   "title": "Needless warnings and stops around a restart (safety.py), all on the safe side",
   "description": "After a heater that stayed on, the warning does not go away while the USB link stays alive, even when the printer has been switched off and on. Pulling the cable out and in frees it. It errs on the safe side. The words on the page are repaired in B66; this ticket is about safety.py noticing the restart by itself.",
   "done_when": "After a real restart of the printer the warning ends by itself. Without a restart it never ends by itself while the heater may still be on. No other warning or limit changes.",
   "note": "PARKED on 2026-12-30 (Larry, after the owner's 'no invented problems'): found by us, not known to have been met by the owner. Not worked on unless the owner has seen it or asks."
  },
  {
   "id": "B87",
   "order": 118,
   "phase": "A2",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/safety.py",
    "../vector-3/team/reports/Stop_pressed_often.md"
   ],
   "title": "Rare false alarm after Stop: \"could not confirm the heaters are off\"",
   "description": "The heat is off, but about 14 seconds after Stop the app says that it could not confirm it, and to use the power switch. It errs on the safe side. The watchdog had no good reading while the heat was on, so it does not know that the nozzle was only just switched off and may still climb a little. Seen 3 of 3 times when a print starts right after connecting and Stop is pressed 22 s after homing began; 0 of 10 when the app had been connected for 4 to 5 s. B46 avoids it for files with our start.",
   "done_when": "The case above gives no false alarm in 20 tries, and a nozzle that really keeps heating after Stop still gives the alarm, as fast as today. No limit changes, and no check or test is weakened.",
   "note": "PARKED on 2026-12-30 (Larry, after the owner's 'no invented problems'): found by us, not known to have been met by the owner. Not worked on unless the owner has seen it or asks."
  },
  {
   "id": "B113",
   "order": 119,
   "phase": "A2",
   "size": "S",
   "status": "Backlog",
   "depends": [
    "B112"
   ],
   "read": [
    "vector3/safety.py",
    "../vector-3/team/reports/B112.md"
   ],
   "title": "Notice a bed that stays warm although it was turned off",
   "description": "After \"off\" has been confirmed, the watchdog only notices a heater that gets hotter. A bed held at 50 or 60 °C, for example by a heater switch that is broken in the printer itself, is never noticed.",
   "done_when": "A bed that does not cool after \"off\" brings the red page with the power switch, after a time that is written down with its reason. No false alarm from a warm room, a bed that cools slowly, or a sensor that stands still, tried with the owner's real cooling logs. The numbers are the owner's.",
   "note": "PARKED on 2026-12-30 with B112: never seen on the owner's printer. Not worked on unless the owner asks."
  },
  {
   "id": "B117",
   "order": 120,
   "phase": "A2",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/cooling.py",
    "vector3/worker.py",
    "../vector-3/team/reports/B62-shemp.md"
   ],
   "title": "Heat counts for the waiting time from the moment it is asked for, not from the next reading",
   "description": "The nozzle is set to heat and the cable comes out before the next reading, about a second. The app never counts that heat. If the sensor is then loose too and reads cold, the app says that hands may go in, in the test with the nozzle really at 144 °C. With a good sensor it says \"Treat the nozzle as hot\". In the owner's app, on every page that asks too_soon_for_hands(). Two things must go wrong at once.",
   "done_when": "As soon as a heating command may have gone out, too_soon_for_hands() counts from it, with the set temperature, also when no reading ever came, the cable came out, or the printer restarted. The same for the bed where hands wait for it. Hands never go in with the nozzle over 50 °C in Shemp's random walks, with the sensor right, stuck and out. A cold start and a normal wait are not longer than today. No safety file, no limit and nothing that is sent changes; if that cannot be, Harpo hears it first.",
   "note": "STOPPED on 2026-12-30: like B112, a fault only made on purpose on the pretend printer, never seen on the owner's. Not worked on unless the owner asks for it. Patches and notes stay where they are, not joined."
  },
  {
   "id": "B118",
   "order": 121,
   "phase": "A2",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/window.py",
    "vector3/panels/paper_test.py",
    "vector3/proof.py",
    "vector3/bed_height.py"
   ],
   "title": "A stuck disk never freezes the window, and STOP with it",
   "description": "The window itself reads 9 small files from the disk at each temperature reading, about once a second, also during a print. If the disk got stuck, the window would freeze, and the STOP button with it. Old, and very rare.",
   "done_when": "During a print, a loading and the Stop test, with every read and write of the settings folder held up for 60 s, the window goes on drawing, and STOP by click and by its key sends the first \"off\" as fast as today. What the pages show stays right: a change of printer, bed height, setup step or plastic is seen as soon as it is now. What locks heat (the Stop test, the bed height) is still read fresh from the disk at the moment of heating, never from memory. Only the window: STOP waiting outside the window is B119. No safety file changes.",
   "note": "STOPPED on 2026-12-30: like B112, a fault only made on purpose on the pretend printer, never seen on the owner's. Not worked on unless the owner asks for it. Patches and notes stay where they are, not joined."
  },
  {
   "id": "B119",
   "order": 122,
   "phase": "A2",
   "size": "S",
   "status": "Backlog",
   "depends": [],
   "read": [
    "vector3/safety.py",
    "vector3/link.py",
    "vector3/proof.py"
   ],
   "title": "STOP never waits for a stuck disk",
   "description": "Before each command that turns heat on, the app reads the Stop test's file while it holds the line to the printer. With that read held up in the middle of a pretend print, STOP did nothing for the 95 s that Zeppo watched: the heat stayed on, and the crash guard did not step in, as the watchdog goes on giving signs of life. Once the disk worked again, the heat was off in half a second. In the owner's app; very rare.",
   "done_when": "With every read of the disk held up for as long as you like, at any moment of a print, a loading and the Stop test, STOP and closing turn the heat off within the times of a Stop today (restart included). The Stop test's file and the bed height are still read fresh before every heat, never from memory; if the disk does not answer in time, the heat is refused in plain words. STOP waits for nothing that has no time limit: every lock on its way is listed in the plan. No new command is sent and no limit changes. The crash guard itself never waits for the disk either: with its log stuck it goes on trying to turn the heat off.",
   "note": "STOPPED on 2026-12-30: like B112, a fault only made on purpose on the pretend printer, never seen on the owner's. Not worked on unless the owner asks for it. Patches and notes stay where they are, not joined."
  }
 ]
};
