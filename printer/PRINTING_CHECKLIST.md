> **This is one printer's old checklist, kept as history. Do not follow it.** It was written before the app and before the first print, and parts are out of date: it uses Pronterface, which has no safety limits, and the first line is no longer drawn along the front. Read [the owner's guide](../docs/guide.md) instead. The `v3_*` scripts it mentions have been removed.

# Vector 3 – printing checklist

Written 2026-12-15. Filament loading and a full print have **not been tested yet**. Do the first run with Claude watching.

Start with the nozzle at 190 °C and the bed at 50 °C. The most allowed for PLA is 210 °C and 60 °C.

---

## 1. Find something to print

1. Go to printables.com, thingiverse.com or makerworld.com and download the **STL** file.
2. Good first picks:
   - [ ] Small: under about **8 × 8 × 8 cm**.
   - [ ] Flat bottom, with no overhangs or supports (search "calibration cube" or "test print").
   - [ ] PLA filament. The orange Eaglemoss filament is very likely PLA (the printer manual says the spool is PLA). If it does not flow easily at 190 °C, stop. Do not raise the temperature.
3. Slice it in PrusaSlicer:
   - [ ] Choose the Vector 3 profile (`vector3_prusaslicer.ini`) and open the STL.
   - [ ] Click **Slice**, then **Export G-code**. Save it somewhere easy to find.
   - [ ] Check the time estimate in the preview. Start with prints under an hour.

## 2. Print it

### Before you start
- [ ] The bed is clear and clean. Cover it with masking tape, as the manual recommends (p13): flat strips, no overlaps. Redo the paper test after first taping it. The plate is acrylic: clean it with a damp cloth when cold, not alcohol or acetone.
- [ ] The printer is on, the USB cable is plugged in and **the hood is down**.
- [ ] **Your Mac can't sleep**, because the print stops if it does:
  - Leave the lid open and the charger plugged in.
  - In Terminal, run `caffeinate -dimsu` and leave it running for the whole print.

### In Pronterface
1. [ ] Double-click `pronterface.command`. Choose the port `/dev/cu.usbserial-A94RR9HL` at `115200` and click **Connect**. **Wait about 11 seconds** for "start" to appear.
2. [ ] **Load filament** (only if none is loaded):
   - Set the nozzle to **190** and wait until it reads about 190.
   - Push filament into the feeder and press **Extrude** (5 mm at a time) until orange plastic comes out smoothly.
   - Pull the blob off with tweezers, not your fingers.
3. [ ] Click **Load file**, choose your G-code, then click **Print**. The printer heats up, homes, draws a purge line along the front, then prints your object.
4. [ ] **Watch the first layer.**
   - Good: the plastic is lightly squashed and sticks to the bed.
   - Bad: the plastic curls up or gets dragged around, or the nozzle scrapes the bed. Press **Pause**, then switch the heater **Off**.
   - If the nozzle is digging into the bed, flip the power switch.

### During the print
- **Don't lift the hood.** The printer ignores commands while the hood is up, so the print would stall with the hot nozzle sitting on the part.
- Check on the print every 10–15 minutes.
- On tall prints, listen for the Z jump near the low end of the bed's travel.
- Emergency stop: **the printer's power switch**.

## 3. After the print

1. [ ] The printer turns its heaters and motors off by itself. Check in Pronterface that both temperatures are **falling**.
2. [ ] **Wait until the bed is under about 30 °C**, then remove the part. Use a plastic scraper if it's stuck, and don't press down hard on the bed.
3. [ ] Once everything is cold, clear strings and blobs off the bed and the nozzle.
4. [ ] Click **Disconnect** in Pronterface, then switch the printer off.
5. [ ] Press **Ctrl+C** in the `caffeinate` Terminal window.
6. [ ] Put the filament reel back in its bag. The filament can stay loaded in the printer.

### Every few prints
- [ ] Redo the paper test at the four bed points (front-left, front-right, back-middle, centre).
- [ ] Look for plastic leaking around the nozzle. The nozzle may not be sealed tightly.

---

**Disconnect Pronterface before running any `v3_*` script.** Only one program can use the printer at a time.
