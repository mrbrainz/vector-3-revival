# What I found: the Vector 3 app today, and how others do it

Larry, UX research, 17 December 2026. Ticket B55.

**No real users have been interviewed or watched.** This comes from pictures of the app, its code, and public web pages. App reviews and forum posts are single opinions, not surveys. Where I say "my view", it is a judgement and not a finding.

## What gets in the way today

1. **The important things are out of sight.** During a print, the window shows "Before you start". The temperatures and the print's progress are further down the page. See `current/5_print_under_way_window.png`.
2. **Everything is shown all the time.** Nine panels are stacked on one page, about three windows tall. With no printer, nearly every button is greyed out. See `1_just_opened_whole_page.png`.
3. **The same news appears in several places.** During a print, four panels each say "The print is using the printer, so nothing else can". See `5_print_under_way_whole_page.png`.
4. **There is too much to read at once.** The paper test opens with three paragraphs, yet you need one instruction at a time. See `7_paper_test_panel.png`.
5. **Headings compete.** After a print, "The print is finished" and "Not yet: the bed is at 48 °C" are the same size. Old file details and warnings sit below them. See `6_print_finished_panel.png`.
6. **You have to find your own way.** Setup sends you to other panels and back. See `2_first_time_setup_window.png`. The Filament panel says "Choose PLA under Material first". See `8_filament_panel.png`.

Worth keeping: the plain, honest wording, red used only for STOP and danger, a STOP that never scrolls away, and the pretend printer.

## What others teach us

**Other 3D printer apps**
- Cura splits its work into three stages: [Prepare, Preview and Monitor](https://core-electronics.com.au/guides/ultimaker-cura-overview/). *My view:* stages suit a beginner better than a wall of tools.
- Fluidd and Mainsail let you [rearrange their dashboards](https://www.obico.io/blog/mainsail-vs-fluidd-vs-octoprint), and that reviewer thinks beginners can cope. One hobbyist still called both ["fussy and not ergonomic"](https://klipper.discourse.group/t/evaluating-klipper/18974) and liked OctoPrint's simpler page. Opinions differ. *My view:* a beginner should not have to tidy the app first.
- Bambu Handy has high ratings and is called easy. Yet one reviewer says [error alerts stopped after an update](https://apps.apple.com/au/app/id1625671285), so they had to open the app to check. *My view:* a missed error is worse than a missing feature.
- Prusa printers start a [setup wizard by themselves](https://help.prusa3d.com/article/selftest-failed-mk3-5-s_686887) at first switch-on, show the result of each step, and let you run it again later.
- Formlabs shows each printer as [Printing or Idle](https://formlabs.com/support/Tracking-Print-Progress-with-Dashboard/), with the time it is due to finish.
- Simplify3D's help starts from [photos of failed prints](https://www.simplify3d.com/resources/print-quality-troubleshooting/): you pick the one that looks like yours. It has 27 problems, which is too many for a first list (my view).

**Other devices you use with your hands**
- Anova's oven app gives photo steps and [an alert when your hands are needed](https://apps.apple.com/us/app/anova-oven/id1482204597). One reviewer, who is blind, complains that app and oven disagree about the water tank. *My view:* never show a state you are not sure of.

**Guides and wording**
- Step-by-step guides suit [rare jobs and beginners](https://www.nngroup.com/articles/wizards/), not jobs done often. People should see the steps, and be able to stop and come back.
- GOV.UK advises [one thing on each page](https://www.gov.uk/service-manual/design/form-structure): it helps people understand, and recover from mistakes.
- The NHS says an error message should focus on [how to fix the problem](https://service-manual.nhs.uk/design-system/components/error-message).

**Stopping, and alarms**
- Safety engineers say a real emergency stop must be [a physical switch, not a button on a screen](https://www.controldesign.com/articles/2021/standards-and-options-for-e-stops/). This is a trade article about machine rules; I did not read ISO 13850 itself. It backs what the app already says about the power switch.
- Someone [ruined a long print](https://forum.duet3d.com/post/259782) because the stop button sat right beside a menu. Others answered that an extra "are you sure?" would slow a real emergency. *My view:* give STOP space of its own, and never ask.
- The UK's safety regulator says alarms should [alert, inform and guide](https://www.hse.gov.uk/humanfactors/topics/alarm-management.htm), and each should have a response. *My view:* if there is nothing to do, it is not an alarm.

**Being a good Mac app (Apple's guidelines)**
- Use [alerts sparingly](https://developer.apple.com/design/human-interface-guidelines/alerts). A [sheet blocks its window](https://developer.apple.com/design/human-interface-guidelines/sheets) until it is closed. *My view:* so no sheets here, as they would block STOP.
- People often push [the bottom of a window off the screen](https://developer.apple.com/design/human-interface-guidelines/sidebars). *My view:* STOP is at the bottom today, and should move to the top.
- Keep [progress honest and moving](https://developer.apple.com/design/human-interface-guidelines/progress-indicators). Today's bar sits at 0% while the bed warms up.
- Do not [rely on colour alone](https://developer.apple.com/design/human-interface-guidelines/accessibility). Support the keyboard and VoiceOver, allow larger text, and calm the movement when asked to.
- One point against my pick: Apple says Mac apps can [show more at once, in fewer levels](https://developer.apple.com/design/human-interface-guidelines/designing-for-macos). So Home must keep every door one click away.

## The principles I drew from this

1. **Show the moment, not the machine.** One screen, one main message, one main button.
2. **STOP, heat and danger never move.** They have the same spot at the top of every page, and nothing covers them.
3. **Say what to do first, then why.**
4. **Never guess.** "Not known" is an answer. "Cool" needs a fresh reading.
5. **Hands-on steps are big and single.** One action on each card, readable from a step away.
6. **Guide the rare jobs and speed up the daily ones.** Setup has cards. A print has one check page.
7. **Interrupt only when it matters:** danger, finished, and safe to take off.
8. **Never by colour alone.** Every state also has words and a shape.

## Qt Widgets or QML?

Qt says [both can look native](https://doc.qt.io/qt-6/topics-ui.html). It recommends its newer toolkit, Qt Quick (QML), for new apps, and still fully supports Widgets for existing ones. I would stay with Widgets: this app exists, its safety parts are built around it, and my pick needs no fancy movement.

## What I could not check

- **Blocked pages:** PrusaLink's review and OctoPrint's forum would not open, so I make no claims from them.
- **Thin evidence:** I found little on Pronterface, touchscreen printers, coffee machines, scales or cutting machines that was good enough to cite.
- **Not tried by hand:** I read about these products and did not use them.
- **Best next step:** watch one or two beginners do a practice print and a paper test with the chosen design, before it is all built.

## The owner's answers (18 December 2026)

Larry asked four questions at the end of `wireframes.html`. The owner answered:

1. **Which direction?** A mix of all three. A's overall layout (a list of places down the side). B's bold text. C's pictures, but only where they give good visual feedback: the paper test (moment 7), levelling, and "What went wrong?".
2. **Where is the Mac at the printer?** Within reach. So words need not be readable across the room. Cards can answer to keys (1, 2, 3, space). Reading steps aloud can wait.
3. **The look?** Keep the yellow workshop look: dark top bar, yellow accent, DIN Condensed headings, as in `vector3/style.py` today.
4. **What to remember about a print?** How it ended, plus a note. No photos.

## What the mix means (Larry's proposal, drawn in `wireframes.html#mix`)

- **Places:** Print, Filament, Bed, Past prints, Help, Printer. Until setup is done, Set up is the first place and Print says "After setup".
- **Each place shows its state in the list**, for example "PLA, 62 g left" or "40 min left". This replaces B's tiles on Home.
- **Each page has B's shape:** one big heading, one main button, the rest quieter.
- **During a print** you can open other places, but only to read them. One sentence says why, and a strip leads back to the print. This fixes A's weak point ("during a print, most places can do nothing") without walls of greyed-out buttons.
- **Danger hides the list.** The whole window becomes the message, as in B. STOP and the last readings stay.
- **Hands-on jobs** (paper test, levelling, loading filament, the Stop test) run as B's cards inside their place, with C's close-up pictures.
- **After a print:** "How did it turn out?" (Good / Not right / Skip) and an optional note, saved in Past prints. "Not right" opens Help at "What went wrong?".
- **Unchanged:** the top bar with STOP, both temperatures and the power-switch line; the safety check table; the wording guide in `words.md`.

Points for the owner to confirm when reviewing the drawings: the place names, and whether Set up should become part of Printer once it is done.

## Added 29 December 2026

- **A preview of the print?** The owner said yes to the simple one: a fixed view of the part on the bed, drawn from the file's own lines. It fills in during a print. No spinning, zooming or layer slider for now.
- A trial on the owner's files drew each in 0.11 to 0.15 seconds. The picture in the wireframes is the calibration cube, drawn by the app.
- The preview is a help and not a safety check. The file check still decides.
- The build plan is in `plan.md`.
