# Vector 3 owner's guide

A short guide to the Eaglemoss Vector 3 for someone new to 3D printing. Yours may differ from what is written here, so each important fact is marked with how well it is known:

- **[Manual]** the printer's own user guide says so. Page numbers are for the full UK manual.
- **[Firmware]** read in the published Vector 3 firmware (the program inside the printer). Printers may hold a different version, so likely but not certain.
- **[One printer]** seen on a single printer. A good clue, not a promise.
- **[Other owners]** from a wire list or settings that other owners published.
- **[Our advice]** a precaution or a limit chosen by this project.

## Before anything else

- **The power switch is the only real emergency stop.** Know where it is, and keep it in reach. No button in an app replaces it. [Our advice]
- The nozzle runs at about 190 °C and the bed at about 50 °C. Never leave the printer alone while it is heating or printing. The app cannot notice every stuck temperature sensor, and the printer can then get much hotter than it shows. That is so for PLA and for ABS. That is why somebody should stay near it. If you see smoke or smell something sharp, use the printer's power switch. [Our advice]
- **Do not count on the printer to notice a heating fault.** It stops heating if the nozzle sensor is unplugged or reads far too hot, but its check for a nozzle that is not heating properly is switched off. It also does not turn the heat off by itself if the computer goes quiet, so a sleeping Mac or a loose USB cable can leave the heaters on. [Firmware]
- Switch off and unplug before touching any wiring or the parts inside. [Our advice]

## Setting up in the app

The app has a First-time setup that takes you through everything in order. It shows the next step on top, and a page for each step. You can leave it after any step and come back later. Start with the pretend printer if you want to practise: nothing you do there counts for a real one.

Its main part is the Stop test, about 10 minutes, once for each printer. You press Stop while the bed moves, and again during a short, low heat. Then the app goes silent as if it had crashed, and its crash guard must turn the heat off. Until all of that has worked on your printer, the app will not heat it or print on it. [Our advice]

The test shows that the app can stop this printer. It does not make it safe to leave alone: nothing in the app can help if the Mac sleeps, the cable comes out, or a part inside the printer is stuck on. [Our advice]

## How this printer behaves

**Connecting restarts it.** When a program opens the USB connection, the printer restarts and forgets where the bed and head are. Wait until it has finished starting, usually 11 to 15 seconds, then home it before any other move. Homing means sending each part to its end switch. [One printer]

The app can connect by itself when you open it: turn that on under Settings. It only connects to the printer you chose before, and nothing heats or moves.

**Only one program can use it at a time.** Close other printing programs first. [One printer]

**The directions are unusual.** [One printer]

- Up and down is the bed, not the head. Homing sends the bed to the **bottom**. In G-code, +Z moves the bed down, away from the nozzle.
- The head goes left to home. The bed goes to the back.

**There is little to stop it going too far.** The firmware lets the head go past its zero point, where only the end switch or the frame stops it. [Firmware, and One printer]

**Beeps and lights.** Three short beeps and a flashing green light at the start of homing are normal. [Firmware, and One printer] So is a beep when the bed temperature is set, even to zero. [One printer]

**A nozzle fan starts by itself** at power-on and after each restart. The other fan on the print head cools the metal fins and is meant to run all the time. [Firmware, Other owners, and One printer]

**Size.** The slicer settings use a bed area of 140 x 135 mm: the head and bed reach 140 mm each way, and the glass starts 5 mm in from the front. [One printer] Other owners' settings used 135 x 110 mm. The height is 120 mm. [Other owners] A metal clip stands above the glass at the front centre, so keep parts away from the front middle.

## The hood

- **Press the hood fully down.** If it is even slightly open, the printer starts up but answers nothing. This looks just like a broken connection, so check the hood first. [One printer]
- **Commands wait while it is up, then run when it closes.** The printer may move as you shut it. Keep your hands clear. [One printer]
- **Lifting the hood is not a stop.** It holds back new commands but does not turn the heaters off. [Firmware]
- Do not lift it during a print: the hot nozzle could be left sitting on the part. [Our advice]
- Let the nozzle fall below 50 °C before you lift the hood after heating. [Our advice]

## Getting the bed ready

Do these in order, with the printer cold: tape, level, paper test. Tape changes the bed height, so always do the paper test again after taping or levelling.

### 1. Tape the bed

1. Use masking tape 48 mm wide. [Manual, p13 and p41]
2. Lay flat strips side by side, touching but **not overlapping**. Fold the ends under. [Manual]
3. Keep nozzle moves away from the **front centre** when the bed is close. A metal clip there stands above the plate. [One printer]

The manual says the plate is acrylic (p43). When it is cold, wipe it with a damp cloth. Do not use alcohol or acetone. Tips for ABS often mention acetone: it ruins acrylic, so keep it away from the plate until you know what yours is made of.

### 2. Level the bed

There are three knobs under the bed: front left, front right and back middle. [One printer] Level means the same distance from the nozzle at every corner.

- **Tightening** a knob pulls its corner down. **Loosening** it lets the corner up. [One printer]
- Bring the bed to the same height at each corner. Turn that corner's knob until a sheet of paper just drags under the nozzle.
- Turning one knob moves the other corners a little, so go round again.
- Never leave a knob slack. A corner that has come off its knob can spring up into the nozzle. [One printer]
- **Do not use a spirit level.** It compares the bed with the ground, not with the nozzle's path.

### 3. Do the paper test

This finds the true distance from the nozzle to the bed when the bed is at the bottom. The printer calls that position 120 mm, but the real gap is different, and **yours must be measured**. Do not copy a number from someone else. [One printer]

1. Wipe any plastic off the cold nozzle and clear the bed.
2. Home the printer.
3. Bring the bed up, slowly near the top, until one sheet of ordinary paper drags but still moves. Make the last moves very small.
4. Do this at the three knobs and at the centre. If the four heights differ by more than about 0.3 mm, level again.

The app has guided steps for levelling and for the paper test.

**Your first layer is the real check.** How the paper feels can vary by 0.3 to 0.4 mm between tries. [One printer]

| What you see | What it probably means |
|---|---|
| Lines lightly squashed, joined and stuck down | About right |
| Plastic curls, lifts or gets dragged along | Nozzle too high |
| Broken or missing lines, scratched tape, small grooves filled in | Nozzle too low |

Change the height 0.1 mm at a time. To move the nozzle **higher**, make the bed height number **smaller**. If the nozzle digs into the bed, use the power switch.

**Before you slice anything:** do your own paper test in the app, with your printer chosen in the Printer panel. When you save it, close PrusaSlicer and open Set up PrusaSlicer in the app, under Settings. It shows what it will write, asks, and then gives PrusaSlicer the settings for your printer, with your bed height in them. Open PrusaSlicer and choose the printer "Vector 3" at the right, once. There is nothing to import. The same settings are also in one file, for importing by hand: `~/Library/Application Support/Vector 3/vector3_prusaslicer.ini`.

If you change a setting in PrusaSlicer, save it under a new name, such as "Vector 3 mine". Then an update from the app never replaces it. [Our advice]

**To get your old PrusaSlicer settings back** after the app replaced or moved them: close PrusaSlicer. In Finder choose Go, Go to Folder, and type `~/Library/Application Support/PrusaSlicer`. Open "Vector 3 backup" there, and in it the folder with the date you want. It has up to three folders: printer, print and filament. Copy the files in each to the folder of the same name in PrusaSlicer. If Finder asks, choose Replace.

Do not import `printer/vector3_template_do_not_import.ini` from this project. It is the pattern the app works from and has no bed height, so PrusaSlicer will not export a print with it.

The app keeps a height for each printer you choose, and will not print on a real printer until it has been measured there. It puts the current height in every print it sends. Files printed from other programs keep the height they were sliced with, so open Set up PrusaSlicer and slice those again after a new paper test.

**Start and end.** Every print needs a start (find the bed, warm up, draw a line) and an end (heat off, bed down). The app's slicer profile has both, so there is nothing to do if you use it. If you use other settings, set the bed size, the nozzle size and the temperatures for the Vector 3, leave the "Start G-code" and "End G-code" boxes both empty, and the app adds its own when it prints. It refuses a file with only one of the two, or with another printer's start. Print a file with empty boxes only with this app. On its own it does not find the bed, so another program could start it in the wrong place.

**Supports.** Plastic cannot be printed on air. If a part of your model hangs out over nothing, set Supports to "Everywhere" in PrusaSlicer. "For support enforcers only" sounds similar, but makes no supports unless you paint them on the part yourself. The app warns you if walls start in mid-air, or if supports are set to "For support enforcers only" and there are none. [One printer]

## Temperatures and fresh air

| Plastic | Nozzle | Bed | Where it comes from |
|---|---|---|---|
| PLA, to start with | 190 °C | 50 °C | Manual, p44 |
| PLA, most the app allows | 210 °C | 60 °C | Our advice |
| ABS, what the manual says | 240 to 260 °C | 90 to 100 °C | Manual, p26 |
| ABS, most the app allows | 230 °C | 80 °C | Our advice, see below |

- Heating the nozzle to 190 °C takes about a minute and a half. It can go about 8 °C too high at first, then settle. [One printer]
- The app cuts the heat at 15 °C over the nozzle setting, or 10 °C over the bed setting. Above 210 °C, so for ABS, it is 10 °C over the nozzle setting too. Other programs may have no such limit. [Our advice]
- The nozzle can keep getting hotter for about half a minute after the heat goes off. [One printer]
- **Let it cool below 100 °C before heating it again.** Reheating from about 160 °C or more can make it cool down for half a minute first, which looks like a fault. [One printer, and it fits the Firmware]
- **Keep the room aired while the printer is hot.** We have not measured any fumes. [Our advice]
- **Look at the reel before you buy ABS.** It must allow 230 °C or less for the nozzle and 80 °C or less for the bed. Many need more. [Our advice]
- **ABS gives off fumes.** Air the room, keep the hood closed and stay with the printer. If you see smoke or smell something sharp, use the printer's power switch. The manual (p47) also says that ABS can catch fire. [Manual, and Our advice]
- **What we do not know about ABS on this printer.** Nobody in this project has printed it yet. The print head may have a plastic (PTFE) lining, which can break down and give off harmful fumes from about 240 to 250 °C. The manual says the build plate is acrylic (p43), which goes soft at about 90 to 100 °C, but on one printer it is a dark board with small holes, and we do not know what that is made of. That is why the app stays under the manual's numbers. ABS may stick less well that way, and large parts may curl. [Our advice]
- **Keep the bed at 60 °C or lower for ABS until you know what your plate is made of.** If you cannot tell, treat it as acrylic. The app allows 80 °C, but an acrylic plate can bend when it gets too hot. Larger ABS parts will probably curl at 60 °C. [Our advice]
- **Slicing for ABS.** The app's profile is for PLA. In PrusaSlicer, start from "Vector 3 PLA" and change these in Filament Settings: Filament type "ABS", Nozzle 230 °C and Bed 60 °C, both in both boxes, and under Cooling switch off "Enable auto cooling" and set "Bridges fan speed" to 0. Save it under a new name, such as "Vector 3 ABS". Slice again, and choose ABS in the app. The bed may go to 80 °C only once you know that the plate can stand it. [Our advice]
- **If the nozzle does not get to 230 °C,** the app turns the heat off and says how hot it got. If it got to 225 °C or more and the reel allows it, slice again with the nozzle at 225 °C. If it stayed below that, this nozzle may not get hot enough for ABS. [Our advice]
- **What to look for the first few times.** Plastic coming from above the nozzle, brown or soft plastic near the nozzle, and, once it is cold, a plate that is no longer flat. If you see any of these, stop and do not use ABS again until you know why. [Our advice]
- **From ABS back to PLA.** Stay on ABS: unload the ABS, load the PLA, and push it through until it runs clean. If the app stops at 100 mm and it is not clean yet, load once more. Then choose PLA. The heat for PLA does not melt ABS, so what is left would block the nozzle. [Our advice]

## Loading filament

Filament is the plastic thread the printer melts. This printer takes **1.75 mm** filament, and its own 100 g spools are PLA. [Manual, p5]

1. With the nozzle cold, lower the bed so there are a few centimetres of clear space under it.
2. Cut the end of the filament at a slant.
3. Push it through the guide in the lid and into the feeder on the print head. Turn it as you push, until it will go no further.
4. Close the hood fully. Heat the nozzle to 190 °C.
5. Feed it in about 5 mm at a time until plastic comes out in a smooth, steady line. Nothing may come out at first.
6. Turn the heat off and let it cool. Take the loose plastic away with tweezers, not your fingers.

**If the motor hums but nothing comes out,** turn the heat off, let it cool and pull the filament out. No tooth marks on it means it stopped short of the drive wheel. Cut a fresh slant and push it further in. [One printer]

**If the spool has no label,** do not trust a bend test: filament thought to be PLA bent and went white instead of snapping. [One printer] If it does not flow easily at 190 °C, stop. Do not raise the temperature to force it.

## When the filament is stuck

**Do not pull it.** On one printer, pulling snapped the filament inside the head, twice. Pushing the stuck piece down and out through a hot nozzle did work. [One printer]

In the app, open Filament and press **Clear a jam**. It asks a few questions first, and then takes you through it:

1. It heats the nozzle to 225 °C, also for PLA, and pushes 3 mm at a time until something comes out. Dark plastic is normal.
2. You go on until it comes out clean.
3. A last test shows whether plastic comes out in a smooth, steady line. For PLA the nozzle cools down first, to do that test at 190 °C.

Stay with the printer, with the hood closed and a window open, and keep pets, birds above all, out of the room. The nozzle stays at 225 °C for 12 minutes at the most, then the heat goes off by itself. It also goes off after 2 minutes without a press. Before you lift the hood, also between two tries, let the nozzle cool to under 50 °C. After two tries that did not work the app stops: more tries can make it worse, so ask somebody who knows 3D printers. Whether 225 °C clears every jam is not known. [Our advice]

## During a print

- Stay near, and watch the whole first layer.
- Keep the hood closed, and the printer plugged into the Mac. Prints are sent over USB, so keep the Mac awake, charging and its lid open.
- Start with something small with a flat bottom, under an hour long.

## Faults, and what to check

| What happens | What to check | How well known |
|---|---|---|
| No answer at all | Hood fully down? Power on? Cable in? Has it finished starting? | One printer |
| `SD init fail` at start-up | Normal with no SD card in. Prints can go over USB instead | One printer |
| Bed reads 2 °C just after connecting | Ignore it for about 3 seconds. If it stays, treat it as a fault and do not heat | One printer |
| `EC:1, Hotend` | The nozzle sensor reads too cold, usually because it is unplugged. Switch off before touching it. Do not heat until it reads room temperature | Firmware, One printer |
| Grinding at the end of homing | **Use the power switch.** The end switch may not be pressed before the head hits the frame. With the power off, check that it clicks first | One printer |
| Bed jerks, buzzes or sticks | Stop moving it. With the power off, look for dirt or something caught, then clean and grease the rods. Afterwards move it slowly (`F150`). Home again, as it may have lost its place | One printer |
| Nozzle stays about 8 °C too cool | Is the nozzle fan always on? A small switch on the print head can force it on, or the two fan plugs may be swapped | Other owners, One printer |
| The fan on the metal fins stops when the nozzle fan is turned off | The two fan plugs may be swapped. **Do not heat** until this is put right, with the power off | One printer |
| Plastic around the nozzle | A small curl on the tip is ordinary. Plastic coming from the joint above it may be a leak: stop and let it cool | One printer, Our advice |
| USB connection drops during a print | Check the cable and keep it away from power leads. Watch the heaters: they may still be on | Other owners, Firmware |

## Switching off safely

1. Turn both heaters off, then watch the readings. They may rise for a moment, but must then **fall**. If they do not, or you cannot tell, use the power switch at once.
2. Leave the power on while it cools, so the fin fan keeps running and you can see the temperatures.
3. Wait until the nozzle is under 50 °C to lift the hood, and the bed is under about 30 °C to take the print off. Use a plastic scraper if it sticks, and do not press hard on the bed.
4. Once it is all cold, clear away loose plastic. Close the app, then switch the printer off.

In an emergency, skip all of this and use the power switch.
