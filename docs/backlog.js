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
  "B47",
  "B48",
  "B49",
  "B50",
  "B55",
  "B56",
  "B63",
  "B64",
  "B76"
 ],
 "activities": [
  {
   "id": "B46",
   "order": 101,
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
   "note": "Groucho is building this in the Groucho copy, and joins it into the team copy after B63 has passed (Larry decided to bring it in, as the owner asked, 2026-12-29). Join the late nozzle start from the public copy by hand: only the B46 parts of early_raise.py, printjob.py and tests/test_start_and_end.py, keeping newer code such as the bed-forward move and the 0-140 bed. The public copy stays as it is. Moe also tests: a bed that warms slowly, so the printer homes again; Stop and Cancel while the nozzle waits; a bed that never gets warm enough ends with the heat off; the page says it is warming the bed. Then Blocked until the owner has seen the exact commands in the new order and done one real print with a whole prime line."
  },
  {
   "id": "B72",
   "order": 102,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/chosen.py",
    "vector3/bed_height.py",
    "tests/test_own_settings.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Past prints, storage half: keep the list of prints safely",
   "description": "The part of B52 behind the pages: a new module that keeps one entry for each print in the settings folder on this Mac: file, printer, start, time taken, bed height used, temperatures, how it ended, how it turned out (Good, Not right or no answer) and a note. It can add, list, answer, note and delete. It takes plain values, so no other file needs to change yet: printjob.py, filecheck.py and panels/ are left alone. It also keeps the filament used, as an estimate or \"not known\". An entry can be opened when a print starts and closed when it ends; if nothing closes it, its ending reads \"not known\", never \"finished\".",
   "done_when": "Entries, answers and notes survive a restart, and an entry can be deleted. A damaged, missing, full-disk or read-only history never raises into the caller or loses the readable entries, and a damaged file is put aside, not overwritten. Adding the same print twice keeps one entry. Tests use a temporary settings folder only. A print that was started but never closed is still listed after a restart, with its ending not known.",
   "note": "Zeppo built it; Shemp passed it in the Zeppo copy on 2026-12-29 (1001 tests, all passed). Waiting to be joined into the team copy at the next pause in Curly's work, then for B52. Larry judges B52 and B72 together."
  },
  {
   "id": "B73",
   "status": "In progress",
   "depends": [
    "B72"
   ],
   "order": 103,
   "phase": "A5",
   "size": "S",
   "read": [
    "vector3/chosen.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Filament left, counting half: keep the estimate",
   "description": "The part of B53 behind the pages: a new module that keeps how much filament is left on the spool, in the settings folder. Plain values in, an estimate out: the spool's size, what a print or a loading used, and a correction by the person. No other file changes yet.",
   "done_when": "A finished print, a part-finished print and a loading each take off only what was used. The person can correct the amount, and it survives a restart. With no spool size entered it says \"not known\", never 0. A damaged file never raises into the caller. Tests use a temporary settings folder only.",
   "note": "Built by Zeppo; Shemp passed it on 2026-12-29 (full run with both B73 and B74: 1153 tests; the one failure came from the test copy having no git folder, and passes once that is fixed). Waiting to be joined. Zeppo, after B72. B53 keeps the page and the warning before a print. Larry judges B53 and B73 together."
  },
  {
   "id": "B71",
   "order": 104,
   "phase": "A9",
   "size": "M",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/filecheck.py",
    "tests/test_filecheck.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Preview, picture half: draw the part from the print file",
   "description": "The part of B65 behind the pages. filecheck.py keeps the printing lines as it reads the file, and a new preview.py turns them into a picture on a thread of its own, never the window's or the printer's. It takes a checked file and gives back a picture, whole or filled up to a given point with the rest faint, in light or dark colours, or a plain \"no picture\". One fixed angle, real size and place on the bed; the part yellow, and brim, supports and other extra lines grey. Fine detail is dropped for very big files. No turning, zooming or layer slider.",
   "done_when": "The cube and the Game Gear door match PrusaSlicer's view in shape, size and place, and a file without line types still draws. Every file check result is the same as before. A failed or slow drawing gives \"no picture\" and never blocks or changes the file check or the print. Stop on the pretend printer is as quick while a very big file is drawn. Moe has tested it joined with B65.",
   "note": "Built by Groucho; Shemp passed round 3 on 2026-12-29 (1019 tests, all passed), after a crash was found and fixed. Fits without B46. Joined next, then Moe tests it with B65, and Larry judges both. Still open: the owner compares the cube and the door with PrusaSlicer's own window, at the practice print."
  },
  {
   "id": "B79",
   "order": 105,
   "phase": "A5",
   "size": "XS",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/file_height.py",
    "vector3/filecheck.py",
    "../vector-3/team/reports/B64.md"
   ],
   "title": "File check: no measured height when none was measured",
   "description": "With no bed height measured, the page says so, but the file check also says \"the latest measurement makes it 134.1 mm\". Both cannot be true. Leave the second one out when there is no measurement. It shows only in practice, as a real printer needs the paper test first.",
   "done_when": "Without a measured height, no message speaks of a measurement. With one, the messages are as before. What the check allows and refuses does not change.",
   "note": "Joined on team/build as a573ef2. Built by Groucho; Shemp passed version 2 on 2026-12-29 (full run of 1019 tests on version 1, then the difference and 242 related tests). Larry: done, once the full run on everything joined is clean."
  },
  {
   "id": "B65",
   "order": 106,
   "phase": "A9",
   "size": "M",
   "status": "In progress",
   "depends": [
    "B64",
    "B71"
   ],
   "read": [
    "vector3/preview.py",
    "vector3/panels/printing.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Show a preview of the part on the bed (page half)",
   "description": "Put the picture from B71 on \"Checking a file\" and \"Printing\". The page shows at once and the picture arrives when it is ready. While printing, the picture fills in and the rest is faint; the page says this is an estimate, from the lines sent. If there is no picture, it says \"No preview for this file\" and everything else works as usual.",
   "done_when": "The picture shows on both pages, light and dark, wide and at the smallest window, and fills in during a practice print. The page never waits for the picture, and a slow, failed or missing one never blocks or changes the file check or the print. Moe has tested both halves joined. The owner has then done a whole practice print, and what they found is dealt with or has a ticket. The size beside the file name says \"58 x 77 x 4.4 mm, with brim and start line\", or gives the part's own size.",
   "note": "Step 3 of the design plan. Curly; the picture itself is B71 (Groucho). Curly can build against a stand-in picture once the two have agreed how the halves meet. Larry judges both together."
  },
  {
   "id": "B74",
   "status": "In progress",
   "depends": [],
   "order": 107,
   "phase": "A4",
   "size": "S",
   "read": [
    "docs/guide.md",
    "vector3/limits.toml",
    "../vector-3/ux/plan.md",
    "../vector-3/ux/words.md"
   ],
   "title": "What went wrong, content half: the problems and what to try",
   "description": "The part of B54 behind the page: a new module with the list of print problems, such as stringing, not sticking, an unreadable bottom or gaps, and for each the things to try, one at a time and in order. Each tip says what to change in the slicer and why, as the owner wants to learn the fixes, and how well it is known. No page and no photos yet.",
   "done_when": "Each problem leads to one clear first step and a next one if that did not help. Every tip has a source or says it is only a common tip. A test shows that no tip goes past the heat limits or the bed height range. Larry has read the text before it is tested. The name and place of each PrusaSlicer setting have been checked, without touching the owner's PrusaSlicer settings.",
   "note": "Built by Zeppo; Shemp passed it on 2026-12-29 (full run with both B73 and B74: 1153 tests; the one failure came from the test copy having no git folder, and passes once that is fixed). Waiting to be joined. Zeppo, after B73. Send Larry the text first. B54 keeps the page, the photos and the \"Not right\" link. Larry judges B54 and B74 together. Larry approved the text on 2026-12-29 (B74-text.md in the shared notes, with four small edits): test against that."
  },
  {
   "id": "B82",
   "order": 108,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [
    "B71"
   ],
   "read": [
    "vector3/printjob.py",
    "tests/test_printjob.py"
   ],
   "title": "Time left: do not promise too little early in a print",
   "description": "Early in a print the time left is too low: with the 37 minute cube it said 29 min at 5%, when about 40 was likely, and 22 at 40%, when about 26 was likely. The likely cause is _seconds_left() in printjob.py: it divides the time since the first plastic by all movement so far, also the moves before the first plastic, so the pace looks faster than it is. Count only the movement since the first plastic.",
   "done_when": "Checked against the times in the owner's real print logs, read only, and not only on the pretend printer, whose pace may differ. From 10% on, the time shown is within about 15% of what was really left. Before that, or while the app cannot tell well, it says \"at least\", such as \"At least 30 min left\". It never jumps back and forth from one minute to the next. What the printer is sent, and when, stays the same.",
   "note": "Joined on team/build as 9da6650. Built by Groucho; Shemp passed it on 2026-12-29 (1026 tests, all passed). On eight real print logs, only read, the six long prints are within 3 to 7% from 10% on; the 8 minute one is 17% off, which Larry accepted., then Curly puts the words \"At least\" on the page and in the list. The check on a new print is B83. Found by Curly on 2026-12-29; Larry's conditions. Wanted before the owner's next long print. Groucho, after B79 and before the rest of B57, which waits longer. The words \"at least\" on the page and in the list: Curly, once Groucho says how the app knows it cannot tell well. If the logs show that 15% cannot be reached, tell Larry what can. Larry has approved the rule (groucho-B82-note.md in the shared notes folder). The check on a new print is B83."
  },
  {
   "id": "B57",
   "order": 109,
   "phase": "A5",
   "size": "L",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/printjob.py",
    "vector3/file_height.py",
    "vector3/early_raise.py",
    "vector3/filecheck.py",
    "printer/vector3_template_do_not_import.ini",
    "groucho-B57-plan.md in the shared notes folder"
   ],
   "title": "The app does the start and end of every print",
   "description": "Today a file must start in exactly the Vector 3 way (home, bed height, slow climb, prime line), which only our PrusaSlicer settings write. Let the slicer's start and end G-code be empty, and have the app add its own start and end when it prints, so any slicer works with only the bed size, nozzle, filament and temperatures set. Files that already have our start keep working.",
   "done_when": "A file with empty start and end G-code prints on the pretend printer with the app's start and end, files sliced with today's settings still print the same, and the file check still refuses unsafe files. A file that homes but never sets the bed height is refused, for real and for practice. A file with only one of the two boxes empty is refused. A file with our own start and an old height still prints with the current height.",
   "note": "Built by Groucho in the Groucho copy (plan: groucho-B57-plan.md in the shared notes folder); Shemp is testing it. Sends exactly the commands of today's files. PrusaSlicer's own standard start, which only got warnings, is now refused (Larry agreed, and wrote the words). Not joined into main before the owner has seen the commands and said yes. Joined after B79 and B82; must work with and without B46."
  },
  {
   "id": "B75",
   "status": "In progress",
   "depends": [],
   "order": 110,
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
   "id": "B77",
   "order": 111,
   "phase": "A5",
   "size": "S",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/bed_height.py",
    "printer/vector3_template_do_not_import.ini",
    "docs/guide.md"
   ],
   "title": "Set up PrusaSlicer, files half: write our presets safely",
   "description": "The part of B58 behind the page: a new module that turns our template into printer, print and PLA filament presets, writes them into a given PrusaSlicer settings folder, says whether they are missing, up to date or out of date, and moves old Vector copies to a backup folder when told to. It uses whatever the template says, so B57 can change that later. It says plainly if PrusaSlicer is not found or is open, as an open PrusaSlicer may overwrite the files.",
   "done_when": "All on temporary folders, never the owner's: the real PrusaSlicer, run with such a folder, slices a cube with the presets and the app accepts the file. A changed template is seen as out of date and updated. The person's other presets and settings stay byte for byte the same. Nothing is deleted: old copies are moved to a backup that can be put back. A full disk, a read-only folder or being killed while writing never leaves a half-written preset. The presets carry the person's own measured bed height. If it has not been measured, no preset is written, and it says to do the paper test first. A new paper test makes them out of date.",
   "note": "Joined on team/build as f572fcf. Built by Zeppo; Shemp passed round 2 on 2026-12-29 (1439 tests, all passed). Leaves the person's own preset alone if it has our name, and says so. Only ever run on temporary folders. Larry judges B58 and B77 together."
  },
  {
   "id": "B78",
   "order": 112,
   "phase": "A2",
   "size": "XS",
   "status": "In progress",
   "depends": [
    "B76"
   ],
   "read": [
    "tests/test_app.py",
    "tests/app_helpers.py",
    "../vector-3/team/reports/B56.md"
   ],
   "title": "Tests: wait until PLA can be pressed",
   "description": "A test can press PLA while the button is still grey, because \"Connected\" can show just before the app has finished connecting. The press is then lost and the test times out. Let the tests wait until the button is enabled. Tests only: the app itself took 30 of 30 presses.",
   "done_when": "No test presses PLA before it is enabled, and the related tests pass 20 times in a row.",
   "note": "Joined on team/build as 872ce0c. Built by Zeppo; Shemp passed it on 2026-12-29 (1439 tests, all passed; no press on PLA is lost even with connecting 1 s slower). Tests only."
  },
  {
   "id": "B66",
   "order": 113,
   "phase": "A9",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B63",
    "B64"
   ],
   "read": [
    "vector3/window.py",
    "vector3/panels/printing.py",
    "vector3/style.py",
    "vector3/printjob.py",
    "tests/test_start_and_end.py",
    "vector3/panels/temperatures.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Clear pages for danger, stopped and \"cannot tell\"",
   "description": "Danger fills the window under the top bar and hides the list, with what to do first and why second. \"You stopped the print\" and \"The app cannot tell how hot it is\" become calm, full pages. Only danger is red. Say the bed was not lowered only when that is so. If the connection is lost, the top bar keeps the last temperature the printer really gave, in the small line, with its age: \"Was 187 °C, 2 min ago\" (under a minute: \"20 seconds ago\"). The big text shows \"--\". \"No reading yet\" is only for when there has been none since the app opened. The app never guesses how far something has cooled.",
   "done_when": "Each fault the pretend printer can make shows the right page from every place. Danger stays until the app knows the heat is off, STOP is never covered, and the questions asked when closing the app still work. After a Stop or fault while the bed moves forward at the end of a print, the page does not say the bed was not lowered. If the app is not sure where the bed is, it keeps the warning. The test that a fault moves nothing checks that no G0, G1 or G28 of any kind is sent, not only G28 Z. With the cable out while heating, both small lines show the last real reading and its age, on every page and in the smallest window, and the age keeps counting. Neither line says Live, Heating or Heater off, as the app does not know. An unplugged sensor's 0 is never shown as a last reading. A new reading replaces the line at once. Choosing another printer, or moving between the real and the pretend one, clears it. Nothing uses the old number to decide that something is safe or cool. After a stopped print has cooled, the page leaves out \"The nozzle and bed stay hot for a while\" and \"Let everything cool\", and keeps that the bed was not lowered. Cancelled before any plastic came out, it says \"Nothing was printed. Check that the bed is empty, then print again from the beginning.\" A red or brown strip and the page under it never say the same thing twice, and no message says both \"Still trying to turn the heaters off\" and \"Heaters are off\" (pictures 20 and 21 in reports/B64). Once the target is reached, the top bar says \"Set to 190 °C\", not \"Heating to 190 °C\".",
   "note": "Step 4 of the design plan. In printjob.py change wording only: what the printer is sent stays the same (found by Moe, team/reports/B47.md)."
  },
  {
   "id": "B69",
   "order": 114,
   "phase": "A9",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B63"
   ],
   "read": [
    "vector3/panels/filament.py",
    "vector3/panels/material.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Filament page: loading and unloading as cards",
   "description": "Put the plastic choice and loading on one page, then one card for each push: \"Is plastic coming out?\" Not yet, Yes or Badly. The time until the heat goes off by itself is always shown. Keys 1, 2 and 3 answer.",
   "done_when": "On the pretend printer, loading and unloading work as before, the heat still goes off by itself if nobody answers, and ABS is still locked. A key answers only the card on screen, once, and does nothing while filament moves.",
   "note": "Step 7 of the design plan. B60 and B62 add to this page, so they are best done after it."
  },
  {
   "id": "B80",
   "order": 115,
   "phase": "A5",
   "size": "XS",
   "status": "In progress",
   "depends": [],
   "read": [
    "vector3/past_prints.py",
    "tests/test_past_prints.py",
    "B52-plan-curly.md in the shared notes folder"
   ],
   "title": "Past prints: tell the page how many entries were put aside",
   "description": "Add put_aside() to past_prints.py: how many damaged entries this run of the app has put aside, whenever they were found, also while saving or answering. B52 needs it to tell the person.",
   "done_when": "The number is right when a damaged entry is found at the start, while saving and while answering, and one entry is never counted twice. Nothing else in the storage changes.",
   "note": "Joined on team/build as 66e31d9. Built by Zeppo for B52; Shemp passed it on 2026-12-29 (1439 tests, all passed, with B77). Larry judges it with B52."
  },
  {
   "id": "B81",
   "order": 116,
   "phase": "A5",
   "size": "XS",
   "status": "Backlog",
   "depends": [
    "B57"
   ],
   "read": [
    "vector3/printjob.py",
    "B52-plan-curly.md in the shared notes folder",
    "B73-handover.md in the shared notes folder"
   ],
   "title": "Know how much filament a stopped print used",
   "description": "Count the filament sent so far in a print (Step.feed_mm and PrintRun.fed_mm), readable while it runs and after it ends. Past prints (B52) and the filament left (B53) both need it for prints that were cancelled, stopped or failed.",
   "done_when": "Finished, cancelled, stopped and failed prints on the pretend printer each give the filament really sent, within 1 mm, with relative and absolute counting. The commands sent and their timing stay exactly the same.",
   "note": "Groucho, after B57. Until then B52 shows \"not known\" for prints that did not finish."
  },
  {
   "id": "B52",
   "order": 117,
   "phase": "A5",
   "size": "M",
   "status": "In progress",
   "depends": [
    "B64",
    "B72",
    "B80"
   ],
   "read": [
    "vector3/printjob.py",
    "vector3/panels/printing.py",
    "vector3/chosen.py",
    "../vector-3/team/reports/B72.md",
    "../vector-3/ux/plan.md"
   ],
   "title": "Keep a history of prints (page half)",
   "description": "Record each print by itself: file, printer, start, time taken, bed height used, temperatures and how it ended. After a print, ask \"How did it turn out?\" (Good, Not right or Skip) and offer a note. Show the list as its own place, Past prints, where entries can be deleted. It is kept only on this Mac, in the settings folder, and a fault in it must never disturb a print. The page opens an entry when a print starts and closes it when it ends.",
   "done_when": "Finished, failed, stopped and cancelled prints each appear once with the right details, the answers and notes survive a restart, and a damaged history file does not stop the app or a print. A print cut off by the app closing or dying appears once, with its ending not known if nothing recorded it. If a damaged entry is put aside, the page says so, also when it is first found while saving or answering.",
   "note": "Step 8 of the design plan. The owner chose a note and no photos (2026-12-18). The storage is B72 (Zeppo). This ticket builds the page and records each print through it. If that needs printjob.py, that part waits until B57 is through. Moe or Shemp tests both halves joined."
  },
  {
   "id": "B53",
   "order": 118,
   "phase": "A5",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B52",
    "B69",
    "B73",
    "B81"
   ],
   "read": [
    "vector3/filecheck.py",
    "vector3/panels/filament.py",
    "vector3/panels/printing.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Track the filament left on the spool",
   "description": "Keep a running estimate of what is left: the person enters the spool's size once, and each print and each loading takes its share off. Warn before a print that needs more than is left, without blocking it. Always call it an estimate, as the feeder can slip.",
   "done_when": "Finished and part-finished prints take off the right length, a print that needs more than is left gives a warning first, and the person can correct the amount. Practice on the pretend printer never takes anything off. Each print and each loading is taken off once, never twice. If the app was closed or died during a print, the next start says the estimate may be too high and asks the person to look at the spool. Not known gives no warning before a print, but the page says it cannot tell if there is enough.",
   "note": "The spool holds 100 g of 1.75 mm filament (manual, p5). A print was lost to a short spool on 2026-12-23, which this warning would have caught before it started. Step 9 of the design plan: the amount shows on the Filament page and in the list. One estimate, whatever printer is chosen, as the spool belongs to the person (Larry). Two printers can be its own ticket if anybody needs it. See B73-handover.md in the shared notes."
  },
  {
   "id": "B60",
   "order": 119,
   "phase": "A5",
   "size": "L",
   "status": "Backlog",
   "depends": [
    "B69"
   ],
   "read": [
    "vector3/printjob.py",
    "vector3/safety.py",
    "vector3/gate.py",
    "vector3/panels/printing.py",
    "vector3/panels/filament.py"
   ],
   "title": "Pause a print to change the filament, then carry on",
   "description": "A Pause button stops at a safe point, draws the filament back, lowers the bed clear of the nozzle, and guides the person through taking the old filament out and feeding the new one in until it flows. Carry on returns to the same place and height. The safety checks keep running, and the nozzle turns off if nobody comes back in time, with the bed kept warm so the part stays stuck. The printer ignores everything while the hood is up, so first find out whether filament can be changed with it closed.",
   "done_when": "On the pretend printer, a paused print carries on with no line missed or printed twice, a forgotten pause turns the nozzle off, and Stop works throughout. On the real printer, the owner changes filament partway through a small cube and it finishes. A pause, or a wait for heat in the middle of a print, does not make the time left jump up and then drop back.",
   "note": "The Parts Tray Holder was lost at 38.1 of 59.9 mm on 2026-12-23, after nearly 10 hours: the spool ran low, and the feeder gripped new filament pushed in behind the old but nothing came out. So take the old piece out first, and check that plastic flows before carrying on."
  },
  {
   "id": "B67",
   "order": 120,
   "phase": "A9",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B63"
   ],
   "read": [
    "vector3/panels/setup.py",
    "vector3/stop_test.py",
    "vector3/panels/connection.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Setup and the Stop test, one step at a time",
   "description": "Show the setup list with the next step on top, then one step on each page, with very large words when it is time to press STOP. Steps lead to the right place and back. What the Stop test does and proves (stop_test.py, proof.py) stays the same. The Printer page gets the new words (words.md 3, 4 and 5), and \"Homed: yes\" is no longer shown: the app speaks up only when the person must act. When it is time to press STOP, a strip above every page says so with the seconds left, and Set up in the list says \"Press STOP now\". The strip is not red, and the app does not change the page by itself. \"Hide the steps\" goes, as Set up now has its own page.",
   "done_when": "All seven steps can be done on the pretend printer, and a person can stop part way and return. A real printer stays locked until the same proofs exist. The Printer page uses the new words (words.md 3, 4 and 5) and does not show \"Homed: yes\". It still says when the person must act. On any page, the person is told to press STOP in time. The strip goes when STOP is pressed or the time is up, and then says what happened. If the pretend printer cannot start, the Printer page says so and what to do, instead of showing nothing.",
   "note": "Step 5 of the design plan."
  },
  {
   "id": "B68",
   "order": 121,
   "phase": "A9",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B63"
   ],
   "read": [
    "vector3/panels/paper_test.py",
    "vector3/panels/bed.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Bed page: paper test and levelling as cards with pictures",
   "description": "One action on each card, with a drawing of the nozzle, paper and bed or a map of the corners. Keys 1, 2, 3 and space answer. Moving the bed by hand and fine-tuning sit below, less prominent. The steps and moves behind them stay the same. While the pretend printer is connected, Bed in the list says \"Practice only\", before and after a practice paper test.",
   "done_when": "On the pretend printer, the paper test and levelling give the same results as before. A key answers only the card on screen, once, and does nothing while the bed moves. A practice paper test never makes the real printer look measured, and with the real printer the list says what is true for that printer. While a paper test or levelling is waiting for an answer, other pages show a strip that leads back to it.",
   "note": "Step 6 of the design plan."
  },
  {
   "id": "B54",
   "order": 122,
   "phase": "A4",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B52",
    "B63",
    "B74"
   ],
   "read": [
    "docs/guide.md",
    "vector3/panels/guide.py",
    "../vector-3/ux/plan.md"
   ],
   "title": "Help with a print that went wrong",
   "description": "Pick what the print looks like from a short list with pictures, such as stringing, not sticking, an unreadable bottom or gaps, and get one thing to try at a time, in order. Only suggest settings inside the app's limits. Say how well each tip is known, as the guide does. \"Not right\" in Past prints and after a print leads here: this ticket builds that link, and B52 only saves the answer. Six problems show first, the rest under \"More problems\", and \"None of these\" is always there. A step that uses the app has a button that goes to that place. \"Close the guide\" goes, as Help now has its own page.",
   "done_when": "Each listed problem leads to one clear first step and a next one if that did not help, and nothing suggests going past the heat limits or the app's bed height range. Choosing \"Not right\" after a print, or opening such a print in Past prints, leads to this help.",
   "note": "Step 10 of the design plan: it goes under Help, and \"Not right\" after a print (B52) leads to it. It needs real photos of failed prints."
  },
  {
   "id": "B58",
   "order": 123,
   "phase": "A5",
   "size": "M",
   "status": "Backlog",
   "depends": [
    "B57",
    "B77"
   ],
   "read": [
    "vector3/bed_height.py",
    "docs/guide.md"
   ],
   "title": "One-click \"Set up PrusaSlicer\" (page half)",
   "description": "A button that writes Vector 3 printer, print and PLA filament presets straight into PrusaSlicer's settings folder, with no importing, and updates them when the app's settings improve (telling the person to restart PrusaSlicer). With the person's OK, it moves old Vector copies (Vector Three, vector3_prusaslicer, the draft) to a backup folder. The guide's import and re-import steps go away.",
   "done_when": "On a Mac with PrusaSlicer, one click then a PrusaSlicer restart shows a Vector 3 printer that slices a cube the app accepts, and a changed template updates it without importing. The page shows what will be written and moved, and asks before it does either.",
   "note": "The part that reads and writes the files is B77 (Zeppo)."
  },
  {
   "id": "B59",
   "order": 124,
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
   "id": "B62",
   "order": 125,
   "phase": "A4",
   "size": "L",
   "status": "Backlog",
   "depends": [
    "B69"
   ],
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
   "done_when": "On the pretend printer, a jam is cleared and flushed, and every fault or walking away turns the heat off. The higher limit cannot be used for printing. On the real printer, the owner runs it from start to finish. \"What went wrong?\" sends people with a jam to this job, instead of saying the app cannot clear one.",
   "note": "Done by hand on 2026-12-23. Pulling back failed at 190 and 217 C and the filament snapped twice; pushing down cleared it at 220-234 C, set to 240. This nozzle is slow over the last few degrees, which the normal heating check takes for a fault. Find out first whether the print head has a PTFE lining (see B20)."
  },
  {
   "id": "B61",
   "order": 126,
   "phase": "A5",
   "size": "L",
   "status": "Backlog",
   "depends": [
    "B57",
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
   "id": "B51",
   "order": 127,
   "phase": "A8",
   "size": "M",
   "status": "Backlog",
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
   "note": "Owner's go-ahead for the idea on 2026-12-17. Step 11 of the design plan: after the new design is in. The first real notification makes the Mac ask \"Allow notifications from Vector 3?\": the owner clicks that, and we then check that one arrives with the app's name."
  },
  {
   "id": "B31",
   "order": 128,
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
   "order": 129,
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
   "order": 130,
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
   "id": "B20",
   "order": 131,
   "phase": "A7",
   "size": "S",
   "status": "Blocked",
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
   "note": "Waiting for the owner: find out whether the print head has a PTFE lining (power off and cold), arrange ventilation, and decide whether ABS is wanted at all. Nothing hotter is tried before that. The hottest so far is 234 C, for the jam on 2026-12-23. [after_off] highest = 225 in limits.toml suits PLA only: ABS needs its own number."
  },
  {
   "id": "B45",
   "order": 132,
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
   "id": "B83",
   "order": 133,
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
  }
 ]
};
