# Words: before and after

Fifteen messages from the app today, and how I would say them in direction B. "Before" is the app's own text, sometimes shortened with "...". Any new safety wording needs the same care as code, so check each one against what the app really does.

## The rules

1. Say what to do first, then why.
2. One message, one idea. Put the rest on the next page or under "All the details".
3. Say it once, in one place.
4. Name the thing the person sees, not the part of the app.
5. A button says what happens when you press it.
6. If the app does not know, it says so.

## The messages

| # | Where | Before | After | Rule |
|---|---|---|---|---|
| 1 | Danger | Could not confirm the heaters are off. SWITCH THE PRINTER OFF AT ITS POWER SWITCH NOW. | **Switch the printer off now.** Use its own power switch. The heat may still be on. | 1 |
| 2 | Beside STOP | Stop turns the heaters and motors off. It can take 15 seconds or more. In an emergency, use the printer's own power switch: nothing in this app can replace it. | Stop can take 15 seconds or more. **Emergency: use the printer's power switch.** (The full text stays in setup and Help.) | 2 |
| 3 | No printer | Not found. Check the USB cable, and that the printer is switched on. | **Plug in your printer.** Connect the USB cable. Switch the printer on. Press the hood fully down. | 1 |
| 4 | Connecting | The printer restarts each time the app connects. This usually takes 11 to 15 seconds: 6 so far. | **Starting the printer.** This takes about 13 seconds. | 2 |
| 5 | No answer | Not answering. First check the hood is fully down: the printer ignores everything while it is up. Then check that it is switched on and the USB... | **Close the hood fully.** The printer does not answer while it is up. Still nothing? Check the power and the cable. | 1 |
| 6 | During a print | The print is using the printer, so nothing else can. Finish it first, or press STOP. (in four panels) | **Printing, about 40 min left.** Back to the print. (one strip) | 3 |
| 7 | File check | Could not tell whether this file has a brim. A 5 mm brim (a thin flat border) helps the print stick to the bed. Check in the slicer. | **There may be no brim.** A brim is a thin border that helps the part stick. You can check in PrusaSlicer. | 2 |
| 8 | File check | Line 8 (G92 Z130): The bed height in this file is out of date: it says 130 mm here, but the latest measurement makes it 134.1 mm... Slice it again with the current printer profile. | **Slice this file again.** It was made for an older bed height, so the nozzle would be 4.1 mm too far from the bed. (line number under "All the details") | 1, 2 |
| 9 | Tick box | I have read the warnings and want to print it anyway | Print without a brim (it names the actual warning) | 4 |
| 10 | Print, not ready | Check the printer, then tick the box. | Tick both boxes first. | 4 |
| 11 | Cooling | Not yet: the bed is at 48 °C. The part can come off when the bed is under 30 °C and the nozzle, now at 181 °C, is under 50 °C. Keep the hood down until then... | **Not yet. Keep the hood down.** Bed 48 °C, waiting for under 30. Nozzle 181 °C, waiting for under 50. | 1, 2 |
| 12 | Cannot tell | The app cannot tell how hot it is now. The printer is not answering. It does that while the hood is up... Treat the nozzle and the bed as hot. | **The app cannot tell how hot it is.** Treat it as hot. Close the hood and the printer answers again. | 6 |
| 13 | After STOP | Stopped by you... Nothing more happens until you press Carry on. | **You stopped the print.** The heat is off, but everything stays hot for a while. (only once the app knows the heat is off) | 2, 6 |
| 14 | Paper test | Lift the hood, slide a sheet of paper under the nozzle and move it about. Then take the paper out, close the hood and answer. Loose: ... Drags: ... Stuck: ... | Card 1: **Lift the hood.** Card 2: **Slide the paper under the nozzle.** Card 3: **Take the paper out. Close the hood.** Then: Loose, Drags or Stuck? | 2 |
| 15 | Filament | Choose PLA under Material first. Only PLA can be loaded for now. | **Is this PLA?** This app can only load PLA for now. Button: Yes, it is PLA | 5 |

## Names to change

| Today | Better | Why |
|---|---|---|
| Material | Plastic, on the Filament page | It is one subject, so one page |
| Move the bed | Move the bed by hand, under Bed | It is a rare tool |
| Homed: yes | (not shown) | The app can deal with it, and says so only when you must act |
| From model to print | How to make a print file | It says what you get |
| Pretend printer | Keep it, and add the word PRACTICE | The name is clear. The screen must be too |
