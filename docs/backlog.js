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
   "id": "B46",
   "order": 101,
   "phase": "A5",
   "size": "S",
   "status": "Blocked",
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
   "note": "WAITS FOR ONE REAL PRINT by the owner. In their app since c59f1e9 (2026-12-29), after their yes (\"Yes, put it in\"). Shemp: only the nozzle's first M104 moves; 8 to 10 s from full heat to the start line on the pretend printer. To look at, in small PLA, beside the printer: is the first line whole from its beginning, and does it start within about 10 s of full heat? Before any ABS."
  },
  {
   "id": "B109",
   "order": 106,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/printjob.py",
    "vector3/safety.py",
    "vector3/gate.py",
    "vector3/panels/printing.py",
    "vector3/panels/filament.py",
    "B60-plan-zeppo.md in the shared notes folder"
   ],
   "title": "The Stop test sometimes does not notice that the hood went up",
   "description": "If the hood goes up in the Stop test while the app asks to press STOP as the bed moves, the app sometimes does not notice (3 of 16 tries on the pretend printer, for 30 s) and goes on asking. No heater is set in that step, and STOP works and leads on.",
   "done_when": "The cause is known and written down first. Then: if the hood goes up just before the bed starts, the app stops asking for STOP as soon as the longest way must be over (about 38 s, never sooner than the bed can really need, also when it is not where the app believes, because it got stuck before), and the page says that the hood is probably up and to keep hands out when closing it, as the bed may still go down then. After giving up, the app does not trust the place of the bed. Every time in 50 tries. test_setup_pages.py::test_the_strip_never_stays_behind[lower-hood] no longer fails when 12 run at once, without being made weaker. If stop_test.py or another safety file must change, Harpo tells the owner what and why before it is built.",
   "note": "Found by Moe on 2026-12-30 in the full run on 4fd51f0 (the one shaky test; also 2 of 12 on e00103b, so it is older): team/reports/full-4fd51f0.md, script test_moe_strip.py beside it. With the nozzle hot, the app noticed the hood 6 of 6 times: only the step without heat was seen to miss it. Groucho looks for the cause first. CAUSE (Groucho, groucho-B109-cause.md): the printer cannot say that the hood is up, it only stops answering, and it never answers while the bed goes down. So \"within a few seconds\" cannot be had: the way itself takes about 11 s. Repair groucho-B109-1.patch (b88d7134), with Moe: moves.py and tests only, no safety file; it also holds for the paper test, levelling and the Bed page. Longest ever measured: 25.7 s for the whole way; it waits 38 s there. v2 (29751c7f): NOT YET (Moe): after a bed that got stuck on an earlier way down the app waits only 15 s and gives up with the hood closed. Harmless, but the words are wrong then. v3: the whole way everywhere, 38 s, without touching stop_test.py. The other two points hold: no move from a wrong place (111 moves), no heater on after giving up."
  },
  {
   "id": "B100",
   "order": 107,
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
   "order": 108,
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
   "order": 109,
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
   "note": "Page by Curly. v3 with B100 and B101 (b6bcdcbe) PASSED by Shemp as a patch on 2026-12-30: 6 whole runs sent only commands on the owner's list, no fault found in any fault, STOP, disk or closing trial. Curly moves it over to B106's words and the 12 minutes, then Shemp looks again. Never ABS chosen by itself after \"I don't know\". NOT joined before the owner's yes to the commands (B101-commands.md). The step to 240 is NOT allowed (the lining is unknown). Not known: whether 225 clears a real jam."
  },
  {
   "id": "B20",
   "order": 110,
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
   "id": "B75",
   "status": "In progress",
   "depends": [],
   "order": 111,
   "phase": "A8",
   "size": "S",
   "read": [
    "Open Vector 3.command",
    "vector3/app.py",
    "vector3/notify.py"
   ],
   "title": "Mac app, wrapper half: an icon and no Terminal window",
   "description": "The part of B51 that does not touch the pages: a wrapper that opens the app with its own icon and no Terminal window, and shows notifications as \"Vector 3\". The crash guard, the log folder and the one-app-at-a-time lock keep working. If Python is missing, it says so plainly.",
   "done_when": "Built and opened from a test folder with the pretend printer and a temporary settings folder: no Terminal window, notifications show the app's name, and the crash guard still turns the heat off if the app is killed. The owner's working app, and how it opens, are unchanged.",
   "note": "Built by Zeppo (ca3a15b on team/zeppo); Shemp passed it on 2026-12-29 (1197 tests, all passed), all but what needs the owner: a real notification with the app's name, and opening it by double-click. Those are checked in B51. Never installed over or beside the owner's working app. Larry judges B51 and B75 together."
  },
  {
   "id": "B51",
   "order": 112,
   "phase": "A8",
   "size": "M",
   "status": "In progress",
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
   "note": "In the owner's copy since 2026-12-30 (0bfb54e), with B75. Open until the owner has double-clicked the icon and seen one notification: ask them first if we may put the icon in Applications. The real alert (when the app cannot start) has never been on a screen."
  },
  {
   "id": "B88",
   "order": 113,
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
   "order": 114,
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
   "id": "B110",
   "order": 114.5,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "../vector-3/team/rules.md",
    "vector3/record.py",
    "vector3/printjob.py"
   ],
   "title": "Carry on with a stopped print, first part: remember it",
   "description": "B61a of Zeppo's plan: a new module unfinished.py keeps a copy of the last print's file with a checksum, its material and bed height, the last line sent, how it ended and whether the bed was lowered; it finds the place to carry on from, or says why it cannot. No page and no button: nothing can be carried on yet.",
   "done_when": "After every way a print can end (done, cancel, STOP, a fault, the cable, the app killed) it knows the truth or says \"not known\", never a wrong place. If a single command of the copy differs, it refuses. A slow, full or refusing disk never holds up a print or changes what is sent: what is sent is the same as before, compared with whole prints. The copy goes when the next print starts, and practice prints are not kept as real ones. Temporary folders only in tests. No safety file and no limit changes.",
   "note": "Made by Harpo from B61-plan-zeppo.md on 2026-12-30. Zeppo builds, Shemp tests."
  },
  {
   "id": "B61",
   "order": 115,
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
   "done_when": "On the pretend printer, a print cut off partway carries on from the chosen layer without the nozzle touching the part. On the real printer, a small cube stopped halfway is finished and the join holds. Before anything moves, the person is asked whether this is the part on the bed, and how high it is: after a stuck or refusing disk the app may still remember the print before.",
   "note": "The join may show or be weak, and a part can come loose as the bed cools, so say so before starting. Plan by Zeppo: B61-plan-zeppo.md. In three parts: B110 (B61a, remembering), the job (needs B60 joined), the cards (need the owner's cold trial: does a part still hold on to the bed once it is cold?)."
  },
  {
   "id": "B59",
   "order": 116,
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
   "id": "B98",
   "order": 117,
   "phase": "A2",
   "size": "S",
   "status": "Blocked",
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
   "note": "Found by Moe on 2026-12-29; older than B66, so it is in the owner's app too. WAITS FOR THE OWNER: first a look, whether the app says that the connection is lost when the real printer is switched off at its power switch. If it does, this can hardly happen, and the ticket may be closed. If not, Harpo tells the owner what changes in safety.py and why, and asks. Curly: in that state the app also sends no more \"off\" until the USB link goes. Harpo read safety.py (_watch, _still_heating): that is on purpose, as the printer has confirmed \"off\" before and heats all the same, so only the power switch helps. For the owner's look, printer/NOTES.md line 149: on 14 December the USB port did vanish when the power was cut at the mains; the printer's own switch is not known. Second small thing in safety.py, from Curly, not urgent and on the safe side: when the printer restarts by itself during a print and the person presses Carry on within about a second, they are stopped once more for the same restart, and must press it again. B66 makes the page say so properly. Third small thing, from Moe, on the safe side: heating in the first moments after the printer starts can end in a needless \"sensor is not reading\" stop. Not tried with the app's own, slower timing. Fourth, from Groucho while on B102: the heat goes on and the cable comes out within about a second, before a temperature was read with the heat on. When the cable is back, the heat goes off, but the red page \"Switch the printer off now\" stays and says that it kept getting hotter with the heat off, which is not true. Cable out and in did not clear it; not tried whether switching the printer off does. Pretend printer: wrong at 0 and 0.3 s, one run each, right at 3 s. Scripts groucho-B102-probe_quick.py and groucho-B102-probe_homing.py in the shared notes folder. The owner was told on 2026-12-30."
  },
  {
   "id": "B87",
   "order": 118,
   "phase": "A2",
   "size": "S",
   "status": "Blocked",
   "depends": [],
   "read": [
    "vector3/safety.py",
    "../vector-3/team/reports/Stop_pressed_often.md"
   ],
   "title": "Rare false alarm after Stop: \"could not confirm the heaters are off\"",
   "description": "The heat is off, but about 14 seconds after Stop the app says that it could not confirm it, and to use the power switch. It errs on the safe side. The watchdog had no good reading while the heat was on, so it does not know that the nozzle was only just switched off and may still climb a little. Seen 3 of 3 times when a print starts right after connecting and Stop is pressed 22 s after homing began; 0 of 10 when the app had been connected for 4 to 5 s. B46 avoids it for files with our start.",
   "done_when": "The case above gives no false alarm in 20 tries, and a nozzle that really keeps heating after Stop still gives the alarm, as fast as today. No limit changes, and no check or test is weakened.",
   "note": "WAITS FOR THE OWNER, after B46 is decided, as B46 avoids most of it. Plan by Groucho, 2026-12-29 (groucho-B87-plan.md in the shared notes folder): about five lines in safety.py; no limit, number or command changes. The price: in this rare case, a heater that is really stuck on is noticed after 20 to 50 s, as after every ordinary Stop, instead of often within 10 s. So the 'as fast as today' in done_when is only true compared with an ordinary Stop. Until then the app stays on the safe side, with a rare false alarm. Groucho, 2026-12-29: it can also come after Cancel; the print is then called \"failed\" instead of \"cancelled\". 5 of 192 runs on a very busy Mac. It makes one test in test_cooling.py shaky now and then. Shemp, 2026-12-30: test_cancelled_before_any_plastic is shaky for this very reason, about 1 of 40."
  },
  {
   "id": "B83",
   "order": 119,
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
   "order": 120,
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
   "order": 121,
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
   "id": "B43",
   "order": 122,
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
   "order": 123,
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
   "id": "B111",
   "order": 124,
   "phase": "A5",
   "size": "XS",
   "status": "Ready",
   "depends": [
    "B109"
   ],
   "read": [
    "vector3/printjob.py",
    "vector3/safety.py",
    "vector3/gate.py",
    "vector3/panels/printing.py",
    "vector3/panels/filament.py",
    "B60-plan-zeppo.md in the shared notes folder"
   ],
   "title": "The strip \"The printer does not answer\" goes away once the printer answers again",
   "description": "After B109 the strip \"The printer does not answer. Is the hood fully down? …\" stays until somebody closes it, also when the printer has long answered again. Then it is no longer true.",
   "done_when": "Once the printer answers again, and so has finished the move, this strip goes away by itself. As long as the printer does not answer it stays, as the warning about hands is in it. Only this one strip: all others stay until they are closed. No safety file and nothing that is sent changes.",
   "note": "From Moe's question and Larry's answer, 2026-12-30. Last in the order."
  }
 ]
};
