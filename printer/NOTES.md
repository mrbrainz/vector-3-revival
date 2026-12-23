> **This is the diary of one printer's repair, not instructions.** Its measurements, settings and faults belong to that one machine, and some early conclusions are corrected further down. For advice that fits any Vector 3, read [the owner's guide](../docs/guide.md).
>
> The `v3_*.py` scripts named here have been removed, because some of them connect to the printer as soon as they start. To read one, use git history: `git show 54c11ae:printer/v3_send.py`. Do not run them.

# Vector 3 revival notes

## Setup (2026-12-14)
- Folder: `vector3/`, venv `.venv` with pyserial 3.5.
- Serial port: `/dev/cu.usbserial-A94RR9HL` — FTDI FT232R USB UART (VID:PID 0403:6001, serial A94RR9HL).
  macOS built-in FTDI driver handles it; no CH340/FTDI driver install needed.
  (This only proves the printer's USB-serial chip is visible, not that the main board is powered or the firmware is talking.)

## Probe runs

### Run 1 — 13:30, `logs/probe_20261214_133016.log`
- Printer state: unknown (not yet confirmed by owner: power switch / hood).
- 115200: opened OK, no boot banner in 6 s. Sent `M115`, `M105` → nothing back.
- 250000: same, nothing at all (no garbage either).
- Conclusion: zero bytes received at either rate. No evidence about board or firmware yet.

## Commands sent to the printer (complete list)
| Time | Baud | Command | Response |
|---|---|---|---|
| 13:30:22 | 115200 | M115 | none |
| 13:30:25 | 115200 | M105 | none |
| 13:30:34 | 250000 | M115 | none |
| 13:30:37 | 250000 | M105 | none |

### Run 2 — 13:32, `logs/probe_20261214_133224.log`
- Printer state (owner-confirmed): mains on, fan loud, front light GREEN, hood down, 24V brick unplugged.
- Ran `v3_probe.py --extra` at 115200, 250000, 57600, 9600.
- No boot banner at any rate. No `ok` at any rate.
- Sporadic garbage (not printable, no clear link to the command just sent):
  - 250000, during M114 window: 71 bytes, e.g. `1e 06 7e 06 86 f8 06 7e e6 80 98 80 ...`
  - 57600, during M105 window: 18 bytes
  - 9600, during M115 window: 4 bytes
- Bytes like 0x00/0x80/0x98/0xf8/0x1e/0x06 at 250000 look like a slower sender read at a faster rate,
  but 115200 gave nothing, so this is not conclusive. Could also be line noise. STOPPED per rule 6.

| Time | Baud | Command | Response |
|---|---|---|---|
| 13:32:30 | 115200 | M115 | none |
| 13:32:33 | 115200 | M105 | none |
| 13:32:36 | 115200 | M114 | none |
| 13:32:39 | 115200 | M119 | none |
| 13:32:48 | 250000 | M115 | none |
| 13:32:51 | 250000 | M105 | none |
| 13:32:55 | 250000 | M114 | 71 bytes garbage |
| 13:32:58 | 250000 | M119 | none |
| 13:33:07 | 57600 | M115 | none |
| 13:33:10 | 57600 | M105 | 18 bytes garbage |
| 13:33:13 | 57600 | M114 | none |
| 13:33:16 | 57600 | M119 | none |
| 13:33:25 | 9600 | M115 | 4 bytes garbage |
| 13:33:28 | 9600 | M105 | none |
| 13:33:32 | 9600 | M114 | none |
| 13:33:35 | 9600 | M119 | none |

### Run 3 — 13:37, listen only, `logs/listen_20261214_133757.log`
- Script `v3_listen.py`: never writes to the port. 15 s per baud, two modes (normal open / DTR+RTS low).
- **115200 baud gives clean text**, identical in both modes, ~10.8 s after the port opens:
  ```
  start
  SD init fail
  PrinterHeight: 120.00
  ```
- Every other rate (250000, 57600, 38400, 19200, 9600) shows the same two bursts as garbage, so 115200 is the real rate.
- The board seems to restart when the port opens, even with DTR held low (same timing both modes); boot takes ~10.8 s.
- Why runs 1-2 failed: the probe sent M115 at +6 s, during that boot delay. Commands sent then are lost
  (and may hold the bootloader up). Fixed: `v3_probe.py` now waits up to 20 s for `start` before sending anything.
- Observations (not conclusions): `start` is the usual Sprinter/Marlin boot line. `SD init fail` = no SD card / no SD
  support. `PrinterHeight: 120.00` is not a standard Marlin/Sprinter line; note it says 120 mm, not the advertised 135 mm.
- Commands sent this run: none.

### Run 4 — 13:42, read-only probe at 115200, `logs/probe_20261214_134234.log`
- Printer state: as run 2 (on, green light, hood down, 24V unplugged).
- Boot: `start` at +10.8 s, then `SD init fail`, `PrinterHeight: 120.00`.
- Replies:
  - M115: `FIRMWARE_NAME:rp3d.com FIRMWARE_URL:http://rp3d.com/ PROTOCOL_VERSION:1.0 MACHINE_TYPE:rp3d EXTRUDER_COUNT:1 UUID:00000000-0000-0000-0000-000000000000`
  - M105: `ok T:19 B:18` (room temperature, both thermistors plausible)
  - M114: `X:0.00Y:0.00Z:0.00E:0.00` (not homed, position is just the power-on default)
  - M119: `x_min:L y_min:L z_max:L` (all three not triggered; Z endstop is at MAX)
- Interpretation (evidence-based, not proven): RP3D-branded firmware. The M115 layout with the all-zero UUID and the
  `ok T:.. B:..` integer temperature reply match Sprinter's output format, which fits the community
  V3-Sprinter-Melzi repo. Board type still unconfirmed (nothing in the replies names it).
- Profile: drafted `vector3_prusaslicer_draft.ini` (gcode_flavor sprinter, 140x140, height 120, 0.4 nozzle, 1.75 mm).

| Time | Baud | Command | Response |
|---|---|---|---|
| 13:42:49 | 115200 | M115 | firmware line + ok |
| 13:42:52 | 115200 | M105 | ok T:19 B:18 |
| 13:42:55 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 13:42:58 | 115200 | M119 | x_min:L y_min:L z_max:L ok |

### Run 5 — 13:56, hood OPEN test, `logs/probe_20261214_135637.log`
- Hood lifted on purpose to see if read-only queries still work.
- Boot banner still printed (`start`, `SD init fail`, `PrinterHeight: 120.00`), but M115/M105/M114/M119 got NO reply.
- Conclusion: with the hood up the firmware ignores all commands, even read-only ones. Hand-pushing the axes
  while reading M119 is therefore not possible. Endstops can't be checked by hand; they'll have to be tested by
  a watched, one-axis-at-a-time homing with the owner ready at the power switch.
- Owner can't see the endstop switches.
- "Frankenstein" (owner's name for the original slicer): could give us the original start G-code. Need the owner's copy.

| Time | Baud | Command | Response |
|---|---|---|---|
| 13:56:52 | 115200 | M115 | none (hood up) |
| 13:56:55 | 115200 | M105 | none (hood up) |
| 13:56:58 | 115200 | M114 | none (hood up) |
| 13:57:01 | 115200 | M119 | none (hood up) |

### Run 6 — 14:22, supervised X move (owner approved), `logs/send_20261214_142212.log`
- Owner confirmed: filament out, head slid to middle by hand, hood closed, finger on power switch.
- New script `v3_send.py`: waits for boot, sends approved commands one at a time, stops on missing `ok` or
  alarm words; refuses heater commands unless `--allow-heat`, always refuses EEPROM/flash-type commands.
- All four commands acknowledged. Firmware now believes X = 5.00 (relative to an un-homed start).
- Physical result (did it move, which way): awaiting owner.
- Motors were left energised (no M84 sent).

| Time | Baud | Command | Response |
|---|---|---|---|
| 14:22:27 | 115200 | G91 | ok |
| 14:22:27 | 115200 | G1 X5 F600 | ok |
| 14:22:28 | 115200 | G90 | ok |
| 14:22:28 | 115200 | M114 | X:5.00Y:0.00Z:0.00E:0.00 ok |

### Run 7 — 14:23, repeat of run 6 (owner asked; heard a noise first time but missed direction), `logs/send_20261214_142324.log`
| Time | Baud | Command | Response |
|---|---|---|---|
| 14:23:39 | 115200 | G91 | ok |
| 14:23:39 | 115200 | G1 X5 F600 | ok |
| 14:23:40 | 115200 | G90 | ok |
| 14:23:40 | 115200 | M114 | X:5.00Y:0.00Z:0.00E:0.00 ok |
- Note: the board restarts on every connect, so each run starts from X=0 in its own memory. Physically the head
  should now be ~10 mm from where the owner left it. Move happens ~15 s after the script starts.
- Owner observed: **+X moves the print head to the RIGHT.** X motor works. Endstop is x_min, so G28 X should
  move the head LEFT to the switch. Direction is consistent with the config; no evidence of a reversed axis.

### Run 8 — 14:24, G28 X (owner approved), `logs/send_20261214_142433.log`
- Sent `G28 X` at 14:24:48. No reply. While waiting, the USB serial device vanished
  (`OSError: [Errno 6] Device not configured`). At 14:24:58 `/dev/cu.usbserial-A94RR9HL` no longer exists.
- M119, M114, M84 were NOT sent.
- Unknown yet: did the owner switch off (if the FTDI chip is powered by the printer, switching off would remove
  the port), or did the printer lose power / reset itself during homing (possible PSU or wiring fault)?
  STOPPED per rule 6 pending owner report.

| Time | Baud | Command | Response |
|---|---|---|---|
| 14:24:48 | 115200 | G28 X | none; USB connection lost |
- Owner report: printer gave **3 beeps**, head moved **all the way left**, then **stalled and ground** against the end.
  Owner switched off at the mains switch (that is why the USB port vanished: the FTDI chip is powered from the printer).
- Conclusion: the X-min endstop did NOT stop the head. Either the switch is broken/disconnected/misaligned, or it is
  not where the firmware expects. Meaning of the 3 beeps unknown.
- No further homing until the X switch is proven to work. Plan: power off, slide head fully left by hand, hood down,
  power on, read M119 with the head parked against the left end.

### Run 9 — 14:28, read-only, head parked fully LEFT by hand (power off while moving it), `logs/probe_20261214_142835.log`
- Owner: can feel the switch at the far left; head pushed against it; hood down; power on.
- M105 `ok T:20 B:19`, M114 `X:0.00Y:0.00Z:0.00E:0.00`, **M119 `x_min:L y_min:L z_max:L`** -> X switch still reads
  NOT pressed with the head against it. Same reading as with the head in the middle.
- So the firmware never sees the X switch change. Candidates: switch not actually actuated by the head, switch
  faulty, connector/wire loose, or M119 on this firmware not reporting what we think. Needs a power-off physical check.

| Time | Baud | Command | Response |
|---|---|---|---|
| 14:28:50 | 115200 | M115 | rp3d.com firmware line, ok |
| 14:28:53 | 115200 | M105 | ok T:20 B:19 |
| 14:28:56 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 14:28:59 | 115200 | M119 | x_min:L y_min:L z_max:L ok |

### X endstop location (owner photo `photos/x_endstop_slot.jpg`)
- Owner can feel but not see the X switch. Photo shows a narrow slot in the grey side panel at the left end of X,
  with a polished rod/pin from the carriage running in it and a small black block at the very end of the slot.
- The switch itself is not visible; it is likely behind the panel, actuated through the slot. Not confirmed.
- Owner prefers not to disassemble. Options: fallback of manual X zero (`G92 X0` after parking head left by hand),
  or a later repair with the panel off.

### Run 10 — 14:45, software-endstop test (owner approved), `logs/send_20261214_144507.log`
- Owner: power off, head slid to middle, hood down, power on.
- Boot banner normal. Sent `G92 X0` -> **no reply in 10 s**. Script stopped; M114, G1 X-5 F300, M114, M84 NOT sent.
- Nothing should have moved (G92 only changes the stored position). Cause unknown: hood not fully down
  (same symptom as run 5), or this firmware doesn't acknowledge G92. Stopped per rule 6.

| Time | Baud | Command | Response |
|---|---|---|---|
| 14:45:22 | 115200 | G92 X0 | none (10 s) |

### Run 11 — 14:45, read-only after owner pressed hood down, `logs/probe_20261214_144555.log`
- All four read-only commands answered normally (T:20 B:19, X/Y/Z 0, endstops all L).
- So run 10's silence was almost certainly the hood not fully closed. The hood switch is sensitive: press it fully down.
- (M114 = 0 here only because the board restarts on every connect; it says nothing about run 10's G92.)

| Time | Baud | Command | Response |
|---|---|---|---|
| 14:46:10 | 115200 | M115 | rp3d.com line, ok |
| 14:46:13 | 115200 | M105 | ok T:20 B:19 |
| 14:46:16 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 14:46:19 | 115200 | M119 | x_min:L y_min:L z_max:L ok |

### Run 12 — 14:46, software-endstop test (owner approved), `logs/send_20261214_144642.log`
- Head in middle, hood fully down.
- After `G92 X0` then `G1 X-5 F300`, M114 reports **X:-5.00**: the firmware accepted a target below zero.
  => **No software min limit on X.** The firmware will happily drive past 0, so it will not protect itself.
- Physical movement: awaiting owner confirmation.
- Observation: all THREE endstops read L in every state tested, and X homing ignored the switch. Three
  independent switch failures is less likely than one shared cause (endstop connector at the board, shared
  wiring, or firmware not reading those pins). Unproven.

| Time | Baud | Command | Response |
|---|---|---|---|
| 14:46:57 | 115200 | G92 X0 | ok |
| 14:46:57 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 14:46:57 | 115200 | G1 X-5 F300 | ok |
| 14:46:58 | 115200 | M114 | X:-5.00Y:0.00Z:0.00E:0.00 ok |
| 14:46:58 | 115200 | M84 | ok |
- Owner confirmed: **head moved ~5 mm left.** Software min limit absent, confirmed physically.
- Decision so far: G92 workaround judged unsafe for a beginner (no limits at either end). No more moves until the
  endstop fault is found. Most likely next step is a power-off inspection for a loose endstop connector.

## Current status (14:47)
- Comms: OK at 115200 on /dev/cu.usbserial-A94RR9HL; ~11 s boot after each connect; hood must be FULLY down.
- Firmware: rp3d.com (Sprinter-style replies). Board type unconfirmed.
- Thermistors: read room temperature (T ~20, B ~19). Heaters never switched on.
- X motor: works, +X = right. X homing ground at left end (switch not detected).
- Endstops: all three always read L. Y and Z never moved. No heat test done.
- Never sent: M104/M109/M140/M190, G28 Y/Z, any flashing command.

## What nickw444/vector3-repetier teaches us (cloned read-only to `ref/vector3-repetier`, commit f95115c, 2020)
Their printer, their Repetier build. Use as reference, not proof about ours.
- **Matches our printer:** 115200 baud; X homes to MIN, Y to MIN, **Z to MAX** (same as our M119 list).
- **Real travel is smaller than the brochure:** X_MAX 142, **Y_MAX 110**, Z_MAX 126; their slicer bed is
  **135 x 110**, height 120. Our firmware also says PrinterHeight 120. Draft profile updated to 135 x 110 x 120.
- **Speed limits:** max feed X/Y 50 mm/s, Z 5.83 mm/s (~350 mm/min); homing X/Y 25 mm/s. Draft profile updated.
- Steps/mm X/Y 78.82, Z 2560. Thermistor type 5, bed 100k-style. Heated bed max 120 C in their config.
- Board: they built for Repetier MOTHERBOARD 62 (Sanguinololu 1.2+, the family the Melzi belongs to). Still not
  proven for our unit.
- **Hood switch, front button, LEDs are on a daughter board talking I2C**, not normal endstops. Explains why our
  stock firmware goes silent with the hood up, and probably the 3 beeps.
- Endstops are plain mechanical switches with pull-ups (theirs worked; no endstop fault mentioned).
- Known problems they hit: **USB dropouts during prints** (blamed on cable routing near power, loose belts, mains
  noise; they eventually added Bluetooth), loose Y belt, flashing needs a MightyCore bootloader via Arduino-as-ISP.
- Useful pointers: wire list PDF https://v3uc.com/assets/Vector_3D_wire_list.pdf and forums at https://v3uc.com/
  (should show where the endstop connectors go); smalcolmbrown/V3-Sprinter-Melzi_1_01 is the stock-firmware rewrite.
- **Our M119 format** `x_min:L y_min:L z_max:L ` (trailing space, H/L) matches Sprinter's M119 code, where H means
  "triggered" after applying the invert setting. So L really is "not triggered" as the firmware sees it.
  Sprinter's default `min_software_endstops = false` also fits run 12 (it went to X -5). Strong sign the stock
  firmware is Sprinter-based.

## Wire list + stock-firmware rewrite (15:30)
Sources (read-only, nothing run): archived wire list `ref/wirelist/Vector_3D_wire_list.pdf`
(Wayback snapshot 2019-08-28 of v3uc.com, sha1 dd5dd14b..., text in `wire_list.txt`) and
`ref/V3-Sprinter-Melzi` (smalcolmbrown, commit 9176d18, 2017: "original Eaglemoss V3 firmware cleaned up").

- **Each limit switch has its own 2-pin plug on the main board**: X = JP2, Y = JP4, Z = JP6
  (pin 1 black = 0V, pin 2 red = signal). All switches are **normally open**. Hood switch is on a separate
  "motor tester" board (J5), which also drives the beeper and LEDs over I2C.
- Main board per the wire list: ATmega1284P, based on an open Melzi-family design, on-board USB-serial and micro-SD.
  Our own evidence fits (FT232R USB chip, `SD init fail`), but nothing from the printer names the board.
- Firmware code (`gcode_M119`): prints `x_min:` then `(READ(pin) ^ ENDSTOPS_INVERTING) ? "H " : "L "`, exactly our
  format. ENDSTOPS_INVERTING = true, firmware pull-ups disabled (board pull-ups assumed). So `L` = switch contacts
  open as seen by the board. X reading L while pressed = **open circuit somewhere in switch -> wires -> JP2 plug**.
- `min_software_endstops = false`, `max_software_endstops = true` in that config: matches run 12 (went to X -5).
- **3 beeps were normal**: the firmware's G28 starts with front LED green flashing + "3 short beeps" + 2 s pause.
- Extra stock M-codes (from the guide; not tried): M211-M232 LEDs, M233-M236/M239 beeps, M237/M238 hood-switch
  warning enable/disable (S1 stores in EEPROM), M240 read/set max Z height (EEPROM; boot shows PrinterHeight).

### CORRECTION to earlier notes
- I wrote "all three endstops always read L" as if that pointed to a shared fault. That was wrong reasoning:
  only **X** has been tested while pressed. Y and Z were never at their switches, so their L readings are just the
  normal "not pressed" state. The wire list also shows three separate plugs. **Only X is known to be faulty.**

### Run 13 — 15:36, Y switch test, bed pulled fully to the FRONT, read-only, `logs/probe_20261214_153639.log`
- Y is the bed (owner pulls the bed). M119 `x_min:L y_min:L z_max:L` -> Y switch not pressed at bed-front.
- Next: bed fully to the BACK and read again.
| Time | Baud | Command | Response |
|---|---|---|---|
| 15:36:54 | 115200 | M115 | rp3d.com line, ok |
| 15:36:57 | 115200 | M105 | ok |
| 15:37:00 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 15:37:03 | 115200 | M119 | x_min:L y_min:L z_max:L ok |

### Run 14 — 15:39, Y switch test, bed pushed fully to the BACK, read-only, `logs/probe_20261214_153931.log`
- **M119 `x_min:L y_min:H z_max:L`** -> **Y switch WORKS**, and is pressed with the bed at the back (Y min = bed back).
- This proves the firmware, pull-ups and M119 reporting all work. The X fault is local to the X switch, its two
  wires, or its JP2 plug on the main board.
| Time | Baud | Command | Response |
|---|---|---|---|
| 15:39:46 | 115200 | M115 | rp3d.com line, ok |
| 15:39:49 | 115200 | M105 | ok |
| 15:39:52 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 15:39:55 | 115200 | M119 | x_min:L y_min:H z_max:L ok |

### Run 15 — 16:31, Z direction check (owner asked to lower bed 5 cm to reach print-head screws), `logs/send_20261214_163135.log`
- Bed could not be moved by hand (leadscrew-driven). Owner asked for 50 mm down. Sent a 2 mm check first because Z
  direction was unverified. Awaiting owner: did the bed go DOWN (away from nozzle)?
| Time | Baud | Command | Response |
|---|---|---|---|
| 16:31:50 | 115200 | G91 | ok |
| 16:31:50 | 115200 | G1 Z2 F300 | ok |
| 16:31:51 | 115200 | G90 | ok |
| 16:31:51 | 115200 | M114 | X:0.00Y:0.00Z:2.00E:0.00 ok |

### Run 16 — Z direction check repeat, 5 mm (owner couldn't see 2 mm; gap > 1 cm before move)
- Sent G91, G1 Z5 F300, G90, M114 (see newest `logs/send_*.log`). Awaiting direction from owner.
- Owner: bed went **DOWN**. So **+Z = bed down / away from nozzle** (consistent with Z homing to MAX = bed at bottom).
- Run 17 — 16:33, `logs/send_20261214_163317.log`: G91, G1 Z43 F300, G90, M114 (Z:43.00), M84 -> all ok.
  Total lowered ~50 mm (2 + 5 + 43). Motors off so owner can work on the print head.
- Owner reported **jolting** while lowering at F300 (possible skipped steps / stiff leadscrew; not diagnosed).
- Run 18 — owner: >3 cm room below bed. Sent G91, G1 Z30 F150 (half speed), G90, M114, M84 (newest `logs/send_*.log`).
  Total lowered ~80 mm.
- Owner: **still jolting at F150** (half speed). So not just speed. Suspects: stiff/dry Z leadscrew or guide rods,
  binding/misalignment, loose coupler, or the motor skipping. **Open issue — inspect Z mechanics before printing.**
  No further Z moves for now. Bed ~80 mm below start position, motors off.

## X endstop found (16:5x) — `photos/x_endstop_inside.jpg`
- Owner removed print head bracket (two hex socket screws) and can now see inside the X housing (left end):
  X belt pulley, two smooth rods, carriage bearing blocks, and a black microswitch with red+black wires and a
  metal lever with a small red roller, facing the carriage.
- **Owner observation: with the head pushed fully left, the switch lever is NOT fully pressed.** Wires look attached.
  => Root cause of the X grind is mechanical: the carriage hits its hard stop before the switch clicks.
- Photo also shows a slotted screw hole on the switch-side mounting plate (possible position adjustment, not
  confirmed) and a brown deposit / old grease on the lower smooth rod.
- Fix plan: power off & unplugged; make the switch click ~1 mm before the hard stop (move switch toward the carriage
  if the mount is adjustable, otherwise a very slight bend of the lever). Verify by hand click, then read-only M119
  with head parked left (expect `x_min:H`) BEFORE any G28 X.

### Run 19 — 18:02, read-only after owner adjusted X switch, `logs/probe_20261214_180217.log`
- Owner: motor slot screws turned out to move the X motor (belt tension), told to re-tension and retighten.
  Owner then adjusted the switch so it clicks.
- Boot banner OK but **no reply** to M115/M105/M114/M119 -> same as hood-up symptom. Asked owner to check hood.

### Run 20 — 18:03, read-only, hood fully down, head parked LEFT, `logs/probe_20261214_180305.log`
- **M119 `x_min:H y_min:H z_max:L`** -> **X switch now registers** after the owner's mechanical adjustment.
  (Y still H because the bed is still at the back.) M105 `ok T:21 B:19`.
- Next: owner reassembles print head, then a supervised `G28 X` retest.
| Time | Baud | Command | Response |
|---|---|---|---|
| 18:03:20 | 115200 | M115 | rp3d.com line, ok |
| 18:03:23 | 115200 | M105 | ok T:21 B:19 |
| 18:03:26 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 18:03:29 | 115200 | M119 | x_min:H y_min:H z_max:L ok |

### Run 21 — 18:04, **G28 X retest** (owner approved), `logs/send_20261214_180442.log`
- Head refitted, parked mid-travel, hood down. G28 X finished with `ok` after ~6 s (no stall/timeout this time).
- After homing: M119 `x_min:H` (resting on switch), M114 `X:0.00`. M84 sent. **X homing works** (pending owner's
  confirmation that there was no grinding).
| Time | Baud | Command | Response |
|---|---|---|---|
| 18:04:57 | 115200 | G28 X | ok (after ~6 s) |
| 18:05:03 | 115200 | M119 | x_min:H y_min:H z_max:L ok |
| 18:05:04 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 18:05:04 | 115200 | M84 | ok |
- Owner confirmed: **3 beeps, slid left, tapped switch, stopped cleanly, no grinding. X AXIS FIXED.**

## Status (18:06)
- X: motor OK (+X = right), switch adjusted mechanically, homing OK. Belt re-tensioned by owner (motor slot screws).
- Y: switch works (pressed with bed at back = y_min). Homing not yet tried.
- Z: +Z = bed down. Jolts when moving (open issue). z_max switch untested. Bed ~80 mm below original position.
- Heaters: untested. Thermistors read room temp.
- To-do later: wipe old grease/dirt off X smooth rods; inspect Z rods/coupler.

### Run 22 — 18:07, **G28 Y** (owner approved), `logs/send_20261214_180656.log`
- Bed slid to middle by owner. G28 Y `ok` after ~5.5 s. M119 `x_min:H y_min:H z_max:L`, M114 `Y:0.00`. M84 sent.
- Awaiting owner confirmation of clean stop.
| Time | Baud | Command | Response |
|---|---|---|---|
| 18:07:11 | 115200 | G28 Y | ok (after ~5.5 s) |
| 18:07:16 | 115200 | M119 | x_min:H y_min:H z_max:L ok |
| 18:07:16 | 115200 | M114 | X:0.00Y:0.00Z:0.00E:0.00 ok |
| 18:07:17 | 115200 | M84 | ok |
- Owner confirmed: **Y homed cleanly. Y AXIS OK.**

## Z mechanism photo (`photos/z_column.jpg`)
- Back column: two smooth guide rods (black clamps at top), plain threaded rod in the middle, bed carriage on
  stacked black linear bearings with a grey 4-screw plate, aluminium coupler at the bottom (motor joint).
- Rods and threaded rod look **dry, no visible grease**; some dirt/residue near the bottom of the guide rods.
- A small red part near the bottom beside the coupler may be the Z-max switch roller (like the X switch). Unconfirmed.
- Likely jolting causes to check: dry threaded rod/nut, dirty rods, loose coupler grub screws, bent threaded rod.
- `photos/z_bottom_coupler.jpg`: bottom of Z. Threaded rod enters a **helical (spiral-cut) flexible coupler**.
  Threads look dry. Old grease/residue ring at bottom of the guide rod. Red/orange wires visible behind the carriage,
  bottom right, plus a grey tab on the carriage that may be the flag that presses the Z-max switch. Switch itself
  not visible. Carriage now appears fairly close to the bottom.

## Run 23 — Z up/down 40 mm test (2026-12-14 21:48, owner approved)
Log: logs/send_20261214_214846.log

| Sent | Reply |
|---|---|
| G91 | `EC:1` / `, Hotend` + ok (after 30 s wait) |
| G1 Z-40 F300 | ok |
| G1 Z40 F300 | ok |
| G90 | `EC:1` / `, Hotend` + ok (30 s) |
| M84 | `EC:1` / `, Hotend` + ok (30 s) |

**ALERT: first ever error code.** Per ref/V3-Sprinter-Melzi source, `EC:1, Hotend` = ERROR_CODE_HOTEND_TEMPERATURE = nozzle
reading at/below MINTEMP (5 °C), i.e. thermistor reads "too cold" — typical of an unplugged/broken thermistor wire
(possible after the print-head / X-housing work). Earlier runs read T:19 B:18–19, so this is new.
Heaters were never on. Stopped; no further commands sent. Owner to report whether Z actually moved.

Owner: nozzle (head) connector had been unplugged → explains EC:1. Bed bottomed out and stuck.

## Run 24 — free Z after nozzle replugged (2026-12-14 21:53, owner approved)
Log: logs/send_20261214_215302.log. v3_send.py ALARM list now also stops on `ec:`.

| Sent | Reply |
|---|---|
| M105 | ok T:19 **B:2** |
| G91 | ok |
| G1 Z-10 F150 | ok |
| M114 | X:0.00 Y:0.00 Z:-10.00 E:0.00 / ok |
| M84 | ok |

Nozzle reads normal again (19 °C). **New concern: bed reads 2 °C** (was 18–19 earlier) — below MINTEMP 5, likely
bed thermistor wire disturbed/pinched when the bed bottomed out. Stopped; awaiting owner check.
Owner: bed did NOT move in run 24; Z motor buzzed (energised but stalled) → mechanical jam at bottom, not software.
Next: owner frees it by hand (power off) by turning the coupler; no more Z moves until it turns freely.

## Run 25 — retry Z up 10 mm (2026-12-14 21:54, owner requested)
Log: logs/send_20261214_215442.log. Same commands as run 24: M105 → ok T:19 B:2; G91 ok; G1 Z-10 F150 ok;
M114 Z:-10.00; M84 ok. No errors reported. Owner to confirm whether the bed moved.
Owner: run 25 — bed moved up but 'jumped' (jerky, like earlier Z jolting). Freed from the bottom.

## Run 26 — Z up 10 mm, watch jump pattern (2026-12-14 21:55, owner approved)
Log: logs/send_20261214_215543.log. G91 ok; G1 Z-10 F150 ok; M114 Z:-10.00; M84 ok. No errors.
Owner: run 26 — moved briefly then stalled/buzzed at the height where the bed sat during lubing. Suspect grime ring / un-lubed band on rods at that height. Next: clean + lube that band, work by hand via coupler before more motor moves.

## Run 27 — Z up 40 mm with owner assisting by hand (2026-12-14 21:58, owner approved)
Log: logs/send_20261214_215828.log. G91 ok; G1 Z-40 F150 ok; M114 Z:-40.00 (after ~16 s); M84 ok. No errors.
Owner: run 27 freed the bed (was caught on something). Bed-to-nozzle gap then ~5 cm.

## Run 28 — Z up 35 mm toward top, leaving ~1.5 cm (2026-12-14, owner asked for "all the way to the top")
Log: logs/send_20261214_215933.log. G91 ok; G1 Z-35 F150 ok; M114 Z:-35.00 (~14 s); M84 ok. No errors.
Owner: run 28 moved smoothly, no jumping. Z now free; bed ~1–2 cm below nozzle. Open issues: z_max switch untested; bed thermistor reads 2 °C.

## v3_zmax.py written (not yet run)
Lowers bed in --step mm (default 1) at F150, M119 after each step, stops at z_max:H or --max mm; then M114, G90, M84.
Stops on no-ok / EC: / error / unreadable M119 / Ctrl-C (still sends G90, M84). Refuses step>2, max>125, feed outside 50-300.
Plan: first run --max 100 (bed starts ~1.5 cm below nozzle; bottom estimated ~110+ mm down).

## Run 29 — v3_zmax.py --max 100 (2026-12-14 22:02, owner approved)
Log: logs/zmax_20261214_220200.log. Started ~1.5 cm below nozzle. M119 L at every 1 mm step until **z_max:H after 88 mm**.
M114 → Z:87.78 (firmware cut the last 1 mm move short at the switch → endstop is checked during G1 moves).
Then M114, G90, M84 all ok. No errors. **Z-max switch WORKS.** All three endstops now verified.

## Run 30 — Z back up 85 mm (owner asked 88; 3 mm margin kept) — log logs/send_20261214_220453.log
G91 ok; G1 Z-85 F300 ok (~17 s); M114 Z:-85.00; G90 ok; M84 ok. No errors.
Owner: run 30 smooth, no jumps. NOTE: nozzle is currently NOT screwed in (print head partly disassembled) → no heat test until refitted; bed-to-nozzle gaps measured earlier are unreliable.

## Run 31 — G28 Z (owner approved) — log logs/send_20261214_220623.log
G28 Z ok after ~17.5 s; M114 Z:120.00 (= PrinterHeight, i.e. homed at bottom); M119 z_max:H (read-only check added); M84 ok. **Z homing WORKS.** All three axes home.

## Run 32 — Z grease work-in: G28 Z, 3x Z40<->Z119 F300, M84 (owner approved) — log logs/send_20261214_220946.log
All ok, no errors. G28 Z 3 s (bed already at bottom). Each 79 mm move ~16 s as expected. Ended at Z119, motors off.
Owner: run 32 — still shakes towards the bottom.

## Run 33 — repeat of run 32 (owner requested) — log logs/send_20261214_221227.log
All ok, no errors; same timings as run 32.
Owner: run 33 — getting better, not ideal.

## Run 34 — bottom 30 mm work-in: G28 Z, G90, 5x Z90<->Z119 F300, M84 (owner requested) — log logs/send_20261214_221509.log
All ok, no errors; ~6 s per 29 mm move. Ended at Z119, motors off.

## Run 35 — Z up 85 mm for owner to wipe rods: G91, G1 Z-85 F300, G90, M84 (owner requested) — log logs/send_20261214_221658.log
All ok, no errors (~17 s). Bed ~86 mm above the switch; motors off for wiping.

Owner put the hood on backwards; stuck on right side (photos/hood_stuck_right.jpg). No commands sent; printer to stay off.
Owner: hood freed and refitted.

## Run 36 — bottom sweep after wiping rods: G28 Z, G90, 5x Z90<->Z119 F300, M84 (owner requested) — log logs/send_20261214_223636.log
STOPPED: G28 Z replied EC:1, Hotend (nozzle sensor reads <5 °C again — likely unplugged/disturbed during hood mishap). Nothing further sent.

Owner: G28 Z in run 36 did not move; nozzle had been disconnected (now reconnected). Owner reports bed is NOT level (off kilter).
Read-only probe (logs/probe_20261214_224059.log): M115 ok; M105 → T:21 B:20. Nozzle sensor OK again; bed sensor now reads normal (was 2 °C in runs 24-25) — intermittent? watch it.
Owner: bed right side lower than left; not loose; unknown if new. Levelling needed later.

## Run 37 — bottom sweep retry: G28 Z, G90, 5x Z90<->Z119 F300, M84 (owner requested) — log logs/send_20261214_224327.log
All ok, no errors, normal timings. Ended Z119 (bottom), motors off.
Owner: run 37 — Z 'so much better' after wiping + re-greasing lower rods. Z axis considered fixed.
Remaining: refit nozzle; level bed (right low); re-check bed sensor (intermittent 2 °C earlier); heat test; finalise slicer profile.

## Run 38 — Z up 85 mm so owner can reach a screw: G91, G1 Z-85 F300, G90, M84 (owner requested) — log logs/send_20261214_230711.log
All ok, no errors (~17 s). Motors off.
Owner worked on a screw/bed wiring. Read-only probe (logs/probe_20261214_231140.log): M105 → T:21 B:20. Both sensors normal.

## v3_heat.py written (not yet run)
M105 → M104 S190 → M140 S50 → M105 every 2 s → after both at target, hold 30 s → M104 S0, M140 S0 (always, incl. on any error/Ctrl-C) → 5 cooling M105 reads.
Aborts early on: >5 min, nozzle >200, bed >58, nozzle <+10 C in 60 s, bed <+3 C in 120 s, any reading <5 C, EC:/error, no ok. Refuses nozzle>190, bed>50.

## Run 39 — heat test (owner approved, head empty) — logs/heat_20261214_231416.log
First M105 → T:21 **B:2** → script refused to heat. NO heater command was sent. Bed sensor intermittent
(B:2 at 21:53/21:54, B:20 at 22:41 and 23:12, B:2 again 23:14 with no movement in between) → loose plug/connection or damaged wire.

Owner had unplugged print-head J1/J2 (2 white / 2 red); advised white=thermistor J1, red=heater J2 per wire list. Replugged.
Read-only probe logs/probe_20261214_232405.log: boot banner OK but NO reply to M115/M105 → same as hood-not-down pattern (runs 5/10/19). Nothing heated.
Hood pressed down. Read-only probe logs/probe_20261214_232516.log: M115 ok; M105 → T:20 B:20. Nozzle thermistor reads normal → print-head plugs correct (white=J1 sensor). Bed also normal this time (still intermittent history).

## Bed "2 °C" explained (2026-12-14 23:27) — read-only v3_watchtemp.py (logs/watchtemp_20261214_2326*.log, _232658.log)
Full raw replies: first 1-2 M105 after the board restarts return `ok T:20 B:2`, then a steady `B:20` every second after.
Every earlier B:2 (runs 24, 25, heat test 39) was the FIRST M105 right after boot; probes that sent M115 first got B:20.
→ Start-up artefact of the firmware's bed reading, NOT (so far) a wiring fault.
v3_heat.py updated: reads M105 once a second until 3 agree within 2 C (max 15 s) before its start check.
Wiggle test with owner moving the wires still useful to confirm.

## Run 40 — HEAT TEST (2026-12-14 23:29, owner approved, head empty) — logs/heat_20261214_232910.log
(First attempt 23:29:00 crashed on my output filter before opening the port: nothing sent; empty log removed.)
Settle: B:2 then B:20 x3 (start-up quirk confirmed again). Start T:20 B:20.
M104 S190 ok, M140 S50 ok. Nozzle 20→52 (23 s)→99 (44 s)→148 (65 s)→178 (87 s)→**plateau 181-182 C, never reached 190**.
Bed 20→50 in ~130 s, then held 49-53 (on/off control), max 53.
5-min limit → M104 S0 ok, M140 S0 ok. Cooling reads 181→180 / 52→50. No errors, no EC.
RESULT: both heaters + both sensors work; shutdown works. CONCERN: nozzle stalls ~8 C under target.
Possible: thermistor not fully seated in heater block after today's head work (would read LOW while block is hotter — check first, cold),
weak PID settings (ref firmware Kp2 Ki0.01 I_MAX80 → steady-state offset), or fan airflow on block.
Ref firmware: M109 waits for target-NZONE (2 or 5 C). No further heating until sensor seating checked.

Owner (cold check): nozzle thermistor seated in block; print-head fan is aimed at the nozzle → fan cooling likely cause of 181 C plateau.
v3_heat.py: added --fan-off (sends M107 before heating); M140 skipped when --bed 0.

## Run 41 — nozzle-only fan-off heat test (owner approved) — logs/heat_20261214_233839.log
Settle: T:52 B:2→39. Start check refused (>40 C: still cooling from run 40). NOTHING sent beyond M105 (no M107, no M104).

## Run 42 — nozzle-only fan-off (owner approved) — logs/heat_20261214_235323.log
Start T:22 B:26. M107 ok, M104 S190 ok, then MY BUG: bed-overshoot check used target 0 (+8) → STOP after 2 s; M104 S0 ok, M140 S0 ok. T peaked 25.
Fixed: bed overshoot now vs max(target, start temp).

## Run 43 — nozzle-only, M107 fan off, 190 C, 240 s (owner approved) — logs/heat_20261214_235405.log
Start T:28 B:26. M107 ok; M104 S190 ok. 28→49 (19 s)→118 (53 s)→181 (87 s)→peak 184 (~104 s)→settled 182 for 2+ min. Never 190.
240 s limit → M104 S0 ok, M140 S0 ok; cooling 182→181. No errors.
Same ~8 C shortfall as run 40 → if the head fan actually stopped, cause is firmware heater tuning (PID offset), not fan.

Owner: a print-head fan kept spinning after M107.
Wire list: head has Fan 1 = filament cooling (blows at print; controlled by firmware ONLY if head switch S1 is UP toward J3; S1 DOWN toward extruder = Fan 1 always on)
and Fan 2 = extruder heatsink fan (always on by design, normal). Next: owner to identify which fan(s) spin and S1 position.

## Run 44 — fan off attempt: M107, M106 S0 (owner requested) — log logs/send_20261215_000426.log
Both ok, no errors (heaters not touched).
Owner: after run 44 the fan they call the 'heatsink fan' STOPPED → it is the firmware-controlled fan (FAN_PIN). Ref firmware sets FAN_INIT 200 at every boot (fan ON after each reset/connect).
If this really is the heatsink fan, slicer M107 would starve the hotend of cooling → must check which fan before printing.

Owner: the controlled fan (stopped by M107) blows on the hotend METAL FINS → it is the heatsink fan on this build. M107/M106 S0 must NOT be used while hot.
Slicer draft updated: M106 S255 in start gcode, cooling=0, fan_always_on=1, fan 100%; nozzle temp 198 (to get ~190 given ~8 C offset, unverified).
Implication: heat-test plateau (182) is NOT the fan (fins fan doesn't cool nozzle) → firmware PID offset.

Owner swapped the two print-head fan plugs (J3<->J6) to match the wire list; both fans spin at power-on.

## Run 45 — fan check after swap: M107 (owner asked to verify) — log logs/send_20261215_002227.log
M107 ok. Owner: ONLY nozzle fan stopped, fins fan kept running → fans now wired as designed.
Slicer draft: normal fan control restored (off layer 1, 35-100%, full by layer 3); M107 in start (firmware turns it on at boot) and end gcode.

## Run 46 — nozzle-only 190 C, nozzle fan off (owner approved) — logs/heat_20261215_002333.log
Start T:22. M107 ok; M104 S190 ok. 43 (19 s)→119 (53 s)→187 (87 s, at target)→overshoot peak 198 C (+8, under +10 abort; ABOVE owner 190 C cap); 30 s hold → SUCCESS.
M104 S0 ok, M140 S0 ok; cooling 196→194. No errors.
CONCLUSION: the 182 C plateau WAS the nozzle fan (mis-wired to always-on). Heater fine. Slicer nozzle temp back to 190.

Owner decision 2026-12-15: nozzle hard cut-off raised to 200 C (overshoot allowance); targets stay max 190 C. v3_heat.py: NOZZLE_HARD_CAP = 200.

## Run 47 — nozzle fan ON full to speed cooling: M106 S255, M105 (owner requested) — log logs/send_20261215_002816.log
M106 S255 ok; M105 T:104 B:2 (B:2 = first-reading-after-boot quirk). Fan left on full.
Read-only probe logs/probe_20261215_003014.log: see M105.
Read-only probe logs/probe_20261215_003417.log.

## Bed levelling prep (2026-12-15)
Nozzle cooled to 31 C (read-only probes). Wrote v3_session.py: holds ONE connection open (no reset, keeps home position), takes commands
via logs/session.fifo; refuses all heater + flash/EEPROM/PID cmds; on alarm/no-ok sends M84 and exits. Not yet run.
Estimate: bed was ~1.5 cm under (unfitted) nozzle at ~86 mm above bottom → Z≈34. Nozzle now fitted → first stop Z50 (≈25-30 mm gap).

## Levelling session started 00:37 (logs/session_20261215_003752.log). Bed has 3 brass hand knobs.
Step 1 (owner approved): G28 ok (~24 s), G90, G1 X67 Y55 F3000, G1 Z50 F300, M114 → X66.99 Y55 Z50. All ok. Session left connected (motors on).
Owner: gap at Z50 ≈ 5-6 cm. Sent G1 Z15 F300, M114.
Owner: gap at Z15 ≈ 3 cm. Sent G1 Z0 F150, M114.
Owner: gap at Z0 ≈ 1 cm. Sent G1 Z-7 F150, M114.
Owner: at Z-7 (~3 mm gap) found nozzle-fan SHROUD hangs LOWER than nozzle tip → stopped raising. Lowered: G1 Z13 F300 (owner approved).
Photo photos/head_shroud_front.jpg: black angled duct at front-left of head hangs down at an angle, bottom edge about level with/below nozzle tip. Front glass clip (metal, 'HOT SURFACE' label) stands above glass at front centre: avoid it when levelling. One brass knob visible front-right under bed.
Session closed (QUIT → M84) so owner can power off to work on nozzle height.
Photos head_side_shroud.jpg, heater_block_nozzle.jpg: heater block sits right up under the black plate; nozzle hex looks flush against block bottom (no visible gap); thermistor (white sleeve) held by small screw in block. Fan + black duct mounted at an angle on left of head, apparently on a screw/pivot where it meets the head. Head board labels visible: J3 Fan1, J6 Fan2, S1 slide switch, Heater.
Assessment: nozzle height is set by the heat-break tube, not the block — lowering the nozzle needs deeper hotend work; first try rotating/raising the duct at its mounting screw.

## Run 48 — bed to bottom for shroud screw access: G28 Z, M84 (owner requested) — log logs/send_20261215_005928.log
Both ok (~21 s). Bed at bottom switch, motors off.

## Levelling session 2 (logs/session_20261215_011415.log) — owner: shroud raised/fixed
G28 ok, G90, G1 X67 Y55 F3000, G1 Z0 F300, M114 → X66.99 Y55 Z0 (expected gap ~1 cm from earlier). All ok.
Owner: gap ~1 cm at Z0, shroud above nozzle. G1 Z-7 F150 sent.
Owner: knobs front-right, front-left, back-middle. Gap at Z-7 ≈ 3-5 mm → G1 Z-9.
Z-9 loose → Z-10.
Centre (X67 Y55) paper drag at Z-10 = reference. Moving to front-left knob guess X15 Y15 (via Z-8).
Front-left (X15 Y15) stuck at Z-10; knob turns but can't lower it enough. Owner approved using FL as reference, lowering 0.2 mm steps: Z-9.8.
FL Z-9.8 stuck → Z-9.6.
FL Z-9.6 stuck → Z-9.1.
FL Z-9.1 stuck, owner: nozzle touching glass → Z-8.6.
FL corner FLOATING (sinks under finger; knob off its thread, spring pushes corner up into nozzle). Lowered to Z-3.6 for owner to re-engage knob.
Owner asked bed to front for knob access: G1 Z10 F300, G1 Y105 F3000 (Y0 = bed at back per y_min).
Owner: FL knob re-engaged, corner firm; levelled roughly with spirit level. Back to FL: X15 Y15, Z-8 (2 mm short of ref).
Owner: buzzing; Z ~1 cm off (Z stalled on the way up to Z-8). Re-home (owner approved): G28, G90, G1 X15 Y15 F1500, G1 Z0 F150, M114.
Owner: jump at old sticky Z height on way up, but gap ~1 cm at Z0 (no big loss). → G1 Z-8 F150 at FL.
FL Z-8 loose → Z-9.5.
FL Z-9.5 loose → Z-10 (reference).
FL Z-10 loose; owner: reset reference at FL → stepping up: Z-10.3.
FL Z-10.3 loose → Z-10.6.
FL Z-10.6 loose → Z-10.9.
FL Z-10.9 loose → Z-11.4.
FL Z-11.4 gap ~1 mm → Z-12.1.
FL Z-12.1 loose → Z-12.3.
FL Z-12.3 loose → Z-12.5.
FL Z-12.5 loose, owner: gap shrinking → Z-12.8.
FL Z-12.8 loose → Z-13.1.
FL Z-13.1 loose → Z-13.4.
FL Z-13.4 loose (owner: keep stepping) → Z-13.7.
FL Z-13.7 loose → Z-14.
**FL drag at Z-14 → NEW REFERENCE Z-14.** Moving to front-right X120 Y15, Z-13 (1 mm short).
FR Z-13 loose → Z-14 (reference).
FR drag at Z-14 (owner). Moving to back-middle X67 Y95, Z-13.
BM Z-13 loose → Z-14 (reference).
BM drag at Z-14 (owner). Round 2: FL X15 Y15 Z-14.
R2 FL was loose, knob adjusted → drag. R2 FR X120 Y15 Z-14.
R2 FR drag. R2 BM X67 Y95 Z-14.
R2 BM was loose, knob adjusted → drag. Final check centre X67 Y55 Z-14.
Centre loose at Z-14 (corners drag at Z-14) → measuring: Z-14.1.
Centre Z-14.1 loose → Z-14.2.
Centre loose at Z-14 and -14.1, DRAG at Z-14.2.
### LEVELLING RESULT (2026-12-15 01:52)
After G28, paper-drag at: FL(X15 Y15) Z-14, FR(X120 Y15) Z-14, BM(X67 Y95) Z-14, centre(X67 Y55) Z-14.2 → centre ~0.2 mm low (slight sag), OK for first print.
Nozzle "Z0" is ~14.1 mm BELOW the firmware's Z0: firmware PrinterHeight 120 vs real ~134.1 (spec sheet said 135).
Slicer start gcode: added `G92 Z134.1` right after G28 so Z0 = nozzle on bed. Unverified for repeatability — re-home and re-check centre before first print.
Repeatability check (owner approved): G28, G90, X67 Y55, Z-12, Z-14.2, M114.
Owner: centre drags at Z-14.2 after fresh G28, no buzzing → homing REPEATABLE. Bed levelled. Session still open at X67 Y55 Z-14.2.
Parked: G1 Z-4 F300 (≈10 mm clearance), QUIT → M84, session closed.

## Filament (2026-12-15)
Two sealed Eaglemoss bags of orange filament with silica gel (photos/filament_bags.jpg). Measured 1.75 mm with calipers (matches profile).
No material label. Assumed PLA (most likely for Eaglemoss V3 kit — NOT confirmed); confirm during loading: should flow easily at 190 C, mild smell.
Bend test: snaps cleanly → consistent with PLA. Final confirmation at loading (flows easily at 190 C).
PrusaSlicer import: 'sprinter' not a valid gcode_flavor key in owner's version → substituted 'reprap' (RepRap/Sprinter). Fixed in .ini: gcode_flavor = reprap.

## Pronterface installed (2026-12-15, owner approved Option 1)
Printrun 2.2.0 from PyPI into vector3/.pronterface-venv (Python 3.12, native arm64 wheels; wxPython 4.3.2). 169 MB on disk.
Brew cask 'pronterface' is disabled (fails Gatekeeper) and GitHub mac build is x64-only → not used.
Launcher: vector3/pronterface.command (double-click). Import check OK; GUI not yet opened. Pronterface has NO safety limits.

## Profile fix + cube sliced (2026-12-15, owner approved; nothing sent to printer)
- vector3_prusaslicer_draft.ini: start move `G1 Z0.3` F350 -> F150; end gcode gained `G1 Z5 F150` (bed down 5 mm) before `G28 X Y`; header updated (bed levelled).
- Sliced xyzCalibration_cube.stl with 5 mm brim (brim set for this slice only, not in the profile) -> `cube_first_print.gcode`. NOT PRINTED YET.
- PrusaSlicer preview shows the part below the bed: believed to be a preview artefact of `G92 Z134.1`. Z values in the file are correct.

## CORRECTION: filament type unknown (2026-12-15)
- Owner did the bend test properly: orange filament does NOT snap; it bends and turns white. The earlier "snaps, so likely PLA" is withdrawn. May be ABS; not confirmed.
- Do not load it until identified. Next: salt-water float test. Heat limits unchanged (190/50).

## Filament evidence (2026-12-15, no printer commands)
- Vector 3 user guide (treatstock STRING_UK_FULL_MANUAL.pdf): p5 "The spool holds 100g of 1.75mm PLA filament"; p25 nozzle must reach 190 C to extrude PLA; p44 defaults 190/50 C; p26 ABS needs 240-260/90-100 C (outside our limits). p43: build plate is acrylic.
- Owner's own search also says the magazine shipped PLA. So the orange Eaglemoss filament is very likely PLA, despite bending/whitening. Final check: flows easily at 190 C.
- Manual p13/p41 recommends covering the build plate with masking tape (48 mm wide, butt-joined, no overlaps, ends folded under). Reverses earlier "skip the tape" advice. Plate is acrylic: avoid alcohol/acetone. Redo paper test after taping.

## B14 first real test with the app (owner approved and pressed every button) — log logs/link_20261215_171635_841865.log
- Connect: `start` after 23 s. First replies T:2 B:2, T:21 B:2, T:21 B:2, then T:21 B:21.
- Hood up: no replies for 14 s, recovered by itself. Then M114 ok, G28 Z ok after 24 s (no M105 replies meanwhile), M84 ok.
- M107, M104 S190 at 17:23:58. STOP at 17:24:45 reading 105: M104 S0, M140 S0, M84 all ok within 0.1 s. Reading went on to 125 at 17:24:54, so the app sent them again and raised the alarm; it then stopped reading. Owner used the power switch at 17:25:46.
- Likely heat lag, not a stuck heater, but not proven: no readings after 125. Fixed the alarm in B28.
- The beep at Stop is normal: the firmware beeps on every M140.
- About 17:38, power back on: the crash guard restarted the board and sent M104 S0, M140 S0.

## B14 cooler Stop test (owner pressed every button) — log logs/link_20261215_194845_866428.log
- Start 19/19 C. M107, M104 S190 at 19:49:39; STOP at 19:50:03 reading 52: M104 S0, M140 S0, M84 all ok. Peak 84 at +23 s; 78 at +60 s; 66 at +120 s; 41 at +270 s. Bed 19 throughout. No alarm. **STOP WORKS, the heater really switches off.**
- Rise of 32 C was more than the model gave, so the allowance after switching off went from 40 C / 30 s to 60 C / 40 s (owner agreed).
- App closed cleanly at 20:12: M104 S0, M140 S0, M84 ok. Printer then switched off.

## B14 Stop while the bed is moving, cold (owner pressed every button) — logs link_20261216_105250_716042, _105414_765658, _105440_313109
- Connect: `start` after 11.5 s. M114, G28 Z ok (2.7 s, already at the bottom). M114 Z:120.00. G90, G1 Z70.00 F150, M114: its reply came 20 s later, once the move had finished, Z:70.00. M105 was answered as normal afterwards.
- 10:54:09 M114, G28 Z. STOP pressed while the bed was moving. The board was busy, so M104/M140 were not sent; the app closed and reopened the port at 10:54:14. Owner: bed stopped in about 1 s.
- No `start` after that: two tries of 25 s each. Green light flashing (it does that during G28). App: "Stopped by you. The heaters were not on. The printer is not connected". Owner switched off. Never heated; last reading 18/18 C.
- Likely cause: printcore sends M105 every 3.8 s until `start`, and that holds the bootloader up. `start` with nothing sent: 10.8 s or 15.0 s on every earlier run. With M105: 22.9, 19.1, 11.5 s, then over 25 s twice, and each time it did come just as an M105 went out. Fixed in B29, not yet proven on the real printer.

## B14 Stop while the bed is moving, repeated with B29 (cold, owner pressed every button) — logs link_20261216_114408_971864, _114627_445372
- Connect in silence: `start` after 10.9 s. Then M114, G28 Z; M114 Z:120.00; G90, G1 Z70.00 F150, M114 Z:70.00 after 20 s.
- 11:46:24 M114, G28 Z. STOP while the bed was moving: port closed 11:46:27.2, reopened 11:46:27.4, `start` 10.9 s later. Owner: bed stopped in about 1 s; the printer beeped and the green light stopped flashing as it came back. 19/19 C throughout. **STOP DURING HOMING WORKS.**
- M104 S0 was sent 0.5 s after `start` but answered only after 1.6 s: the board is deaf for 2.1 s after `start` while it looks for an SD card. The app gave up after 1 s and never sent M140 S0 (both heaters were already off from the restart). Fixed: the app now waits for `PrinterHeight`, the last start-up line.

## B14 Stop with the hood up, then moving-bed Stop again (cold, owner pressed every button) — logs link_20261216_121437_166562, _121515_961468, _122130_205562
- Hood lifted: no reply to M105, "Not answering" 2 s later. STOP with the hood up at about 12:15:15: board restarted, `start` after 10.9 s (it starts with the hood up). M104 S0 sent, no reply until the hood closed at 12:16:10, then ok and a beep. **STOP WITH THE HOOD UP WORKS** (the restart does it; M140 S0 is not sent then).
- Then M114, G28 Z (9.9 s), G90, G1 Z70.00 F150, M114, G28 Z; STOP while moving at 12:21:29. Bed stopped in about 1 s, `start` after 10.9 s, then M104 S0 ok and M140 S0 ok. 20/19 C throughout.

## B14 numbered lines and Pronterface (cold, owner beside the printer)
- tools/check_lines.py: M110 N-1, then M105 as lines N0-N7, all ok. N5 sent with a wrong checksum: `Error: checksum mismatch, Last Line:4`, `Resend:5`, `ok`; sent again, ok. M104 S0, M140 S0, M84 ok. **NUMBERED LINES AND RESEND WORK.**
- Eight M105 straight after start-up all gave B:2: the false bed reading lasts by time (about 3 s), not by count.
- Pronterface connected (M105 only): the app refused with "Pronterface is using the printer", and connected once Pronterface was closed.

## B14 a restart really turns the heater off (owner beside the printer, pressed every button) — logs link_20261216_123258_657226, _123639_767435
- 20/20 C. M107, M104 S190 at 12:36:13. Hood lifted at about 12:36:33. STOP with the hood up: port reopened 12:36:39.8, `start` 10.9 s later. M104 S0 sent at 12:36:53 but not answered until the hood closed at 12:38:10.
- First reading then, 91 s after the restart: 74 C, and falling steadily: 69 at +20 s, 60 at +60 s. Still heating, it would have been near 185 (run of 2026-12-14: 181 C after 87 s). Bed 20 C. **OPENING THE PORT TURNS THE HEATER OFF, even with the hood up.** B14 done.

## B15 paper test after taping, first try (cold, owner pressed every button) — log logs/link_20261216_155930_134559.log (both tries)
- Start: M104 S0, M140 S0, M107, G28 Z, G28 X Y, G90, then at each point G1 X.. Y.. F3000 and G1 Z.. F150 steps, M114 around every move. End: M104 S0, M140 S0, G28 Z, M84. A start at 16:04 was ended early; the full run was 16:11-16:25. 21-25 C throughout.
- Paper drags: front left 133.9, **front right 132.9**, back middle 133.8, centre 133.9 (after a fresh G28, so no slip). Not saved: front right about 1 mm too high. Cause unknown; the tape is fine and the knob was snug.

## B15 second try, after the owner turned the front right knob
- 16:38: M84, G28 Z, G1 Z110, Z100, Z90 F150 (bed up for knob access). Then the same start commands at 16:43.
- Front left drags at 134.0. Front right still loose with one sheet at Z-14.10, the closest allowed: now too low. The app asked for 2-5 sheets but the owner did not notice, so how low is unknown. Ended at 16:47: M104 S0, M140 S0, G28 Z, M84 ok.
- A spirit level is no use here: it compares the bed with the ground, not with the nozzle's path.

## B15 levelling and the paper test that passed (cold, owner pressed every button) — log logs/link_20261216_170337_355624.log
- Level the corners (M104 S0, M140 S0, M107, G28 Z, G28 X Y, then per corner G1 X.. Y.. F3000, G1 Z-5.40, Z-12.40, Z-12.90, Z-13.40, Z-13.90 F150, and Z-5.40 again): four sessions between 17:04 and 17:55, with G1 Z110, Z100, Z90 F150 in between for knob access.
- Paper test 17:30-17:39: 133.6, 133.4, 133.7, 133.8 (0.4 apart, not saved). Levelled again; front left, front right and back middle all dragged at 133.9.
- **Paper test 17:55-18:04 PASSED: height 133.56 mm saved.** Paper dragged at about Z-13.48 front left and front right, Z-13.68 back middle, about Z-13.43 centre. 29/27 C, heaters off throughout, ended with G28 Z, M84.
- Minutes earlier the same corners were called "drags" at 133.9, so the feel of the paper varies by 0.3-0.4 mm. If the first layer does not stick, the nozzle is probably too high.
- The profile's first line ran along the front edge (Y2) at 0.3 mm, where the metal clip stands above the glass. It now runs up the left side, X10 from Y15 to Y80. Never printed with the old one.
- Cube sliced with PrusaSlicer 2.9.8 from its command line: printer/cube_20mm.gcode. File check: no problems.
- The slicer profile is now vector3_prusaslicer.ini (was vector3_prusaslicer_draft.ini).

## B16 loading filament, first tries (owner pressed every button) — log logs/link_20261216_182352_464251.log
- M107, M104 S190 at 18:27:17 from 22 C: 186 after 85 s, peak 198, then 186-194. Hood closed throughout.
- 20 feeds from 18:28:56 to 18:32:47 (each G92 E0, G1 E5 F60, G4 P1, G92 E0), one more at 18:35:34. The feed motor hums and moves the filament in, but only some of the time: it slips. No plastic came out. M104 S0, M140 S0 at 18:35:22.
- **Reheating from warm:** M104 S190 at 167 C (18:36:08) and 177 C (18:37:09): the reading fell to 158 and 160 and turned only after 35-40 s, so the watchdog stopped both ("not heating up properly"), correctly by its rule. It then rose 15 C, from heat already on its way. The heater is fine. Cause, which fits the published firmware (Kp 2, I max 80): while off, the integral winds down to -80, so above about 160 C there is no power at first, and full power only below about 120 C. The app now waits for under 100 C (B32).
- Filament pulled out with no tooth marks: it had stopped short of the drive wheel. With the end cut at a slant and turned while pushing, it went in further by hand. 18:50: M107, M104 S190, two feeds, and **orange plastic came out of the nozzle**. M104 S0, M140 S0.

## B17 FIRST PRINT: 20 mm cube (owner beside the printer, pressed every button) — same log
- printer/cube_20mm.gcode, every command in that file, 18:54:12 to 19:33:55. Before it: M110 N-1, M104 S0, M140 S0, G90, M82, G92 E0. After it: M104 S0, M140 S0, M107, M84. At temperature by 18:56:13, first line at 18:57.
- **FINISHED.** No resends, no errors, the printer never stopped answering. Nozzle about 187-194 C while printing, bed up to 55 C (set to 50). Longest gap between temperatures 7 s, so they are answered during a print. Owner: first layer flat and sticking.
- Heat was switched on with the nozzle still at 117 C, and it heated straight away, as the B32 sums say it should below about 120 C.
- Cube: about 20 mm on every side with a ruler (the calipers are unreliable). Sharp corners, readable letters, no gaps, solid bottom, one fine string at the end, one or two brim edges bumpy. **Some plastic around the nozzle**: not yet known if it is ordinary ooze or a leak.
- Photos of the nozzle after the first print: only a small curl of ooze on the tip. The joint with the block, and the sides of the block that can be seen, are clean: no leak seen (B34). The tape at the front left corner and back edge is not lifting: the owner folded the overhang back on itself on purpose, so it peels off easily (corrected 2026-12-17).

## B19 first Benchy (2026-12-16, printed by the owner) — log logs/link_20261216_200149_946250.log
- ~/Downloads "3DBenchy by Daniel Noree - CC0 1.gcode", profile settings unchanged, bed height 133.56. About 109,000 numbered lines, no resends. Nozzle averaged 189-191 C. Clean hull and arches.
- Chimney rough: its layers took 4-5 s each with the fan already on full. Infill shows underneath: 3 bottom layers of see-through filament. Rear text unreadable, common at this size.
- The "CT3D.xyz" grooves underneath (one layer deep, about 2 mm wide) are in the file but came out filled. Likely the nozzle is slightly too close; not proven.
- Test files: printer/benchy_base_up_0.1.gcode and _0.2.gcode, the bottom 1.1 mm with 5 solid layers and the nozzle 0.1 / 0.2 mm higher. Cut from a full slice; they pass the file check.
- Do not use PrusaSlicer's "Z offset" for this: before the first line it moves the nozzle lower than the first layer (0.2 mm instead of 0.4). Corrected by hand in the test files. Change the bed height instead: 0.1 mm more room is a height 0.1 mm SMALLER (133.46).
- benchy_base_up_0.1.gcode printed 2026-12-17 (log logs/link_20261217_111208_758549.log, no resends): stuck well, lettering only just starting to show, so still too close. The outline faded to nothing on the right, the prime line was broken and the tape has fine scratches.
- Part of the cause: the paper dragged at about 133.43-133.48 in the centre and 133.68 at the back, and the app saves the middle of the range (133.56). Prints sit in the centre, where that is about 0.1 mm too close. Heat may add to it: the paper test is done cold. Not measured.
- printer/height_ladder.gcode: four one-layer patches 0.2, 0.3, 0.4 and 0.5 mm higher; the tabs on the front edge give the tenths.
- Height ladder printed 2026-12-17 from 12:00 (same log). **0.2 mm higher is best**: slot open, solid, stuck. At 0.3 a corner came loose and was dragged; at 0.4 and 0.5 large parts did not stick. The owner set the bed height to 133.36 with the new buttons.
- Profile: 5 bottom layers, slowdown_below_layer_time 10 and min_print_speed 5 (chimney layers about twice as long). Not yet printed.

## B19 second Benchy (2026-12-17, printed by the owner) — log logs/link_20261217_121359_546235.log
- `3DBenchy updated.gcode`, sliced with the tuned profile at G92 Z133.36. Ended 14:39:40 with M104 S0, M140 S0, M107, M84. No resends or errors. Heaters confirmed off and cooling (98/47 C at 14:42).
- Chimney round, solid and clean. Infill no longer shows underneath and the base lines are joined. Minor hairs; one long string from the chimney at the end of the print.
- The letters underneath are still not readable, rough in the middle. They are in the first layer of the file, 0.3 mm deep, and the next layer bridges over them; clear filament hides what is left. Height left at 133.36: the next step up let a corner come loose.

## 2026-12-18 — Reach test (cold, owner at the printer), `logs/link_20261218_1515*.log`
- Owner measured the glass with a ruler: 140 x 140. After G28 the nozzle is in line with the left edge, about 5 mm in front of the glass.
- Bed raised to 80 mm below the nozzle (G1 Z66.64 F150) to see better. Y stepped 110, 115 ... 140 and X 135, 140 at F1500: all smooth, no grinding.
- At Y110 the nozzle was 35 mm from the back edge (back edge at Y145); at X135 about 10 mm from the right edge.
- So the glass is X 0-140, Y 5-145, and the head reaches 0-140 both ways (the firmware's own limit). Owner chose a slicer bed of 140 x 135 (X 0-140, Y 5-140), accepting the front clip (B31) for now. Gate limits x_max/y_max set to 140.
- Ended with G1 X70 Y70, G28 Z, M84. Heat stayed off (nozzle 24 C at most).

## 2026-12-23 — Filament jam cleared (owner at the printer), five logs from `logs/link_20261223_091915*.log` to `link_20261223_110859*.log`
- Cause: the reel ran low during a long print, and the owner pushed a new piece in behind the old one, as Claude had suggested. The feeder gripped it but nothing came out; print cancelled at 38.1 mm. The new piece is orange, unlabelled and from a different batch from the orange that flowed at 190 C on 2026-12-16. **Its type is still unknown**: it came out black, but both PLA and ABS darken when overheated.
- Did not work: five 5 mm pulls at 190 C (`G1 E-5 F60`); a pull by hand at about 217 C with the feeder motor off; a pull with pliers after heating to 190 C with the spring loosened. The filament snapped inside the head twice. **Do not yank it.**
- Worked: spring screw tightened again, `M107`, `M104 S240`, eight pushes DOWN of 3 mm (`G92 E0`, `G1 E3 F40`, `G4 P1`, `G92 E0`) at 220-234 C, with good filament behind the stub. It came out molten and black. Then a flush: `M104 S225`, 24 pushes (72 mm) at up to 230 C, until it ran clean orange. After that, four 5 mm feeds from the app at 190 C flowed smoothly.
- Limits: the owner approved 240 C for this job only. It ran from a one-off script with the watchdog and crash guard on, cutting off 12-15 C above the setting. limits.toml was not changed and ABS is still locked.
- Heater: from cold, about 100 s to 210 C, then slow. Set to 225 it was only at 217 C after 2 min 40 s, and the watchdog stopped it ("not heating up properly"), before any pull. Set to 240 it reached 230 C in about 2.5 min and 234 C at most. Set to 225 again, it did reach 225-230 C once kept hot for longer. **234 C is the hottest this nozzle has been.** For the last two runs, up to 14 C below the setting counted as reached.
- Feeder (owner's photos): the filament goes in beside a cross-head screw on top of the metal block, with a strong spring under it that seems to press the filament against the drive wheel. Before it was touched, about 5 mm of thread showed under the screw head (estimated from a photo). It was set back to about that.
- Not checked: whether the print head has a PTFE lining, which can give off harmful fumes from about 240 C. No smell or smoke was reported.
