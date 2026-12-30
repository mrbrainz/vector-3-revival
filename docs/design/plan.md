# Building the new design: the plan

Larry, 29 December 2026. Ticket B55. The drawings are in `wireframes.html` ("Your mix").

The owner said yes to building all the steps on 29 December. Each still needs their yes before it is committed or merged.

## In short

| Step | What you will see | Size | Needs |
|---|---|---|---|
| 1. The new frame (B63) | A list of places down the side. STOP and both temperatures always at the top. | Medium | - |
| 2. The Print page (B64) | Check the file, print, cool down: one clear page at a time. | Medium | 1 |
| 3. The preview (B65) | A picture of the part on your bed, which fills in as it prints. | Small to medium | 2 |
| **Try it** | **You do a practice print from start to finish, and say what feels wrong.** | | 3 |
| 4. When things go wrong (B66) | Danger fills the window. "Stopped" and "cannot tell" get their own clear pages. | Medium | 1, 2 |
| 5. Setup and the Stop test (B67) | A setup page of its own, one step at a time. | Medium | 1 |
| 6. Bed (B68) | Paper test and levelling as cards with pictures. Keys 1, 2 and 3 answer. | Medium | 1 |
| 7. Filament (B69) | Loading and unloading as cards. | Medium | 1 |
| 8. Past prints (B52) | How each print ended, how it turned out, and your note. | Medium | 2 |
| 9. Filament left (B53) | An estimate in the list, and a warning before a print that needs more. | Medium | 7, 8 |
| 10. What went wrong? (B54) | Pick a picture, get one thing to try. | Medium | 1, 8 |
| 11. A proper Mac app (B51) | Its own icon, no Terminal window. | Medium | 1 to 7 |

After step 3 the everyday path is done. Steps 4 to 7 can then be done in any order. The app must work after every step, so we can stop anywhere.

## Rules for every step

- The printer code is not touched: `gate.py`, `safety.py`, `guard.py`, `link.py`, `limits.toml` and the heat limits stay as they are.
- STOP is always in view, never greyed out, never covered. No pop-up blocks it.
- Work happens on a separate copy (a git worktree) of `vector-3-revival`, against the pretend printer, with `VECTOR3_SETTINGS` set to a temporary folder.
- All tests pass before a step is called done. A test is changed only when the layout it checks has moved, never to drop a safety check.
- New wording follows `words.md`. Safety wording is checked against what the app really does.
- Each step ends with screenshots, light and dark, wide and narrow, for the owner to look at.
- A place appears in the list only when it has something in it. No empty "coming soon" pages.

## The steps

### 1. The new frame (B63)
**Build:** the top bar (temperatures, STOP, the power-switch line), the list of places, and one page showing at a time. Today's panels move in as they are.

**Each place says how it stands,** in one short line, using only what the app knows: Set up "Step 3 of 7", Print "Printing" or "Ready", Filament the plastic or "Not chosen", Bed "Measured" or "Not measured", Printer its connection. Never "Ready" while something stops a print. Time left comes with step 2, grams left with step 9.

**Small window:** the list stays at the side if it fits in a window no wider than today's smallest. If it does not, it becomes a row along the top.

| Place | Today's panels |
|---|---|
| Set up (first, until it is done) | First-time setup |
| Print | Print a file |
| Filament | Filament, Material |
| Bed | Paper test and levelling, Move the bed |
| Help | From model to print |
| Printer | Connection. Setup moves here once it is done. |

**Files:** `window.py`, `style.py`, `panels/__init__.py` (each panel names its place), `panels/temperatures.py`, wording in `panels/setup.py` and `panels/printing.py`.

**Found in the code, and must be handled in this step:**
1. **Hiding the Filament panel turns its heat off** (`hideEvent` in `panels/filament.py`). Changing page hides a panel, so a stray click would end the job. Keep the heat-off, and have the list ask first: "Leave and turn the heat off?"
2. **The Stop test says STOP is "at the bottom of this window".** So does the cancel message. STOP moves to the top, so these words must change in the same step.
3. **The "pretend printer" note is inside the Connection panel.** It would vanish on other pages. The PRACTICE label must be on every page from the start.
4. **The danger, stopped and notice strips** stay above the page for now, so they are seen from every place.

**Done when:** every existing feature can be reached. STOP, temperatures, danger strip and PRACTICE label show on every page, down to the smallest window. Leaving a hot filament job asks first, and leaving turns the heat off. The Stop test passes on the pretend printer.

### 2. The Print page (B64)
**Build:** the Print panel split into pages: Ready, Checking a file, Printing, Cooling down, Finished. Time left becomes the biggest thing, and also shows in the list. A print file can be chosen or dragged onto the page. During a print, other places are read-only, with one sentence and a strip back to the print. "How did it turn out?" waits for step 8, as there is nowhere to keep the answer yet.

**Files:** `panels/printing.py`, `window.py`. Not `printjob.py`.

**Done when:** a practice print goes from file to "The part can come off now". Finished, cancelled, stopped and failed prints each end on the right page. Every reason why Print cannot be pressed still shows. Refusals and warnings are never hidden under "All the details". A dragged file gets the same check as a chosen one, and a drop during a print changes nothing.

### 3. The preview (B65)
**Build:** a fixed view of the part on the bed at its real size and place. Yellow is the part. Grey is the brim, supports and other extra lines. While printing, the picture fills in and the rest is drawn faintly.

**How:** `filecheck.py` already follows every move, so it keeps the printing lines as it goes. A new file, `vector3/preview.py`, turns them into a picture on its own thread, away from the window and the printer work.

**Tried on 29 December,** with throwaway code, reading files only:

| File | Printing lines | Extra reading time | Drawing time |
|---|---|---|---|
| Cube | 13,565 | about 0.01 s | 0.15 s |
| A bigger part | 8,729 | not measured | 0.11 s |
| Made-up big file (that part 60 times over) | 523,740 | not measured | 5.2 s |

So very big files need a limit: the page shows at once, the picture arrives when ready, and fine detail is dropped if there are too many lines.

**Limits:** progress in the picture is an estimate, taken from the lines sent. It cannot see the real print. It cannot be turned or zoomed.

**Done when:** the cube and the bigger part match PrusaSlicer's view for shape, size and place. A file without line types still draws. A preview that fails or is slow never blocks or changes the file check or the print. During a drawing of a very big file, the pretend printer still stops as quickly as without it.

**Watch out:** B56 (supports warning) and B57 (start and end of a print) change `filecheck.py` too. Do not build them at the same time as this.

### Try it
The owner does a whole practice print and says what felt slow, unclear or missing. If possible, one other beginner does too. Changes come before more building.

### 4. When things go wrong (B66)
**Build:** danger fills the window under the top bar and hides the list. "You stopped the print" and "The app cannot tell how hot it is" become calm, full pages. "Cancel this print?" already sits in the page and stays there.

**Files:** `window.py`, `panels/printing.py`, `style.py`.

**Done when:** each fault the pretend printer can make shows the right page from every place. Danger stays until the app knows the heat is off. Hiding the pages behind it causes nothing worse than the heat-off already does. The questions asked when closing the app still work.

### 5. Setup and the Stop test (B67)
**Build:** the setup list with the next step on top, then one step per page. "PRESS STOP NOW" is very large. Steps lead to the right place and back. The Printer page gets its new words too (`words.md` 3, 4 and 5), and "Homed: yes" goes: the app speaks up only when the person must act.

**Files:** `panels/setup.py`, `panels/connection.py`. Not `stop_test.py` or `proof.py`: what the test proves stays the same.

**Done when:** a new person can go through all seven steps on the pretend printer, stop part way and return. A real printer is still locked until the same proofs exist.

### 6. Bed (B68)
**Build:** one action per card, with the side-view and corner drawings. Keys 1, 2, 3 and space answer. Moving the bed by hand and the 0.1 mm fine-tuning sit quietly below.

**Files:** `panels/paper_test.py`, `panels/bed.py`. Not `paper_test.py` in the main folder, `levelling.py` or `moves.py`.

**Done when:** the paper test and levelling give the same results as before. A key only answers the card on screen, once, and does nothing while the bed moves.

### 7. Filament (B69)
**Build:** the plastic choice and loading on one page, then a card for each push: "Is plastic coming out?" Keys 1, 2 and 3 answer.

**Files:** `panels/filament.py`, `panels/material.py`.

**Done when:** loading and unloading work as before, the heat still goes off by itself if nobody answers, and ABS is still locked. A key answers only the card on screen, once, and does nothing while filament moves.

**Watch out:** B60 (change filament in a print) and B62 (clear a jam) also belong here. Do them after this step.

### 8. Past prints (B52)
**Build:** the Past prints place, "How did it turn out?" and the note.
No photos: the owner chose a note only. "Not right" is saved here. The link from it to "What went wrong?" is built in step 10.
**Done when:** as B52 says.

### 9 to 11. Filament left (B53), What went wrong? (B54), a proper Mac app (B51)
As their tickets say, in the places drawn. B54 also adds the link from "Not right" to its page, so it comes after B52. It needs real photos of failed prints, and its tips need checking.

## Two choices I have assumed

The owner has been told both and has not objected. Both stay easy to change:
- The places are called Print, Filament, Bed, Past prints, Help and Printer.
- Set up moves inside Printer once it is done.

## Tickets

B63 to B69 are steps 1 to 7. B51 to B55 were updated to match.

The building has the owner's yes. Commits, merges and pushes still need their yes each time.
