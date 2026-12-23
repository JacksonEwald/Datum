# What's new in Datum

## 0.10.0

Kit parts: the screw holes and openings for the parts in the ELEGOO ESP32 electronics kit.

- **Add → Kit part** (J). Pick a face, pick a part, and Datum cuts all its screw holes and openings in one step. Move it with Centre, and turn it with Turned.
- **32 parts:** the ESP32 board and its USB-C port, the 0.96 inch OLED, GY-6500 motion sensor, power supply module, ULN2003, RC522, relay, the L293D and 74HC595 chips, the 28BYJ-48 stepper, SG90 servo, DC motor and fan, ultrasonic sensor, PIR sensor, DHT11, IR receiver, joystick, keypad, buttons, potentiometer, photoresistor, thermistor, tilt switch, both 7-segment displays, LEDs, the RGB LED, buzzers and breadboards.
- **Just the screw holes, or just the openings.** Handy when the board is screwed to the back plate and only its window is in the front.
- **How far:** through one wall (the normal choice, for the front of a case), all the way through, or to a depth. Pockets a part sits in, like the keypad's or the breadboard's, stop at their own depth.
- While the step is chosen, the part's board outline shows on the face, so you can see where it sits.
- The printer correction makes kit cuts bigger too. Mirror and Repeat can copy a kit part.

Try the new [ESP32 case](https://github.com/JacksonEwald/Datum/blob/main/examples/esp32-kit-panel.datum.json): an OLED window, the ultrasonic sensor's eyes, a joystick, two buttons and an LED on top, the USB-C port in one side and the power module's jack and USB in the other.

The sizes come from common datasheets, and kit modules vary, especially ESP32 boards. Each part says it isn't checked yet. Measure yours before you print.

Designs from 0.9.0 open as before. Designs saved in 0.10.0 need 0.10.0 or newer.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.10.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.9.0

Holes for real screws, the first part of the robotics toolbox.

- **Pick a screw.** In a Holes step, choose M2, M2.5, M3, M4 or M5 and the hole is the ISO size for it. Pick a **close**, **normal** or **loose** fit. Choose **None, type it** to type any size, as before.
- **Countersunk holes** for flat-head screws, so the head sits flush.
- **Nut pockets.** A hex pocket where the hole starts holds a nut so it can't turn.
- **Heat-set insert holes.** Picking an insert makes the hole the right width, and 1 mm deeper than the insert.
- If the wall is too thin for a head or a nut, Datum tells you how thick it needs to be.
- **Edit → Printer correction.** Printed holes usually come out a little small. Type how much, and every hole, countersink and nut pocket gets that much bigger. It's saved in the design, a new design keeps it, and one undo takes it back.

Try the new [hole test plate](https://github.com/JacksonEwald/Datum/blob/main/examples/hole-test-plate.datum.json). It has every screw size front to back, close, normal and loose left to right, and an M3 countersink, nut pocket and insert hole along the back. Print it, try your screws, and you'll know your printer correction.

Heads, nuts and inserts vary by maker. These sizes fit the common ones, so check yours before printing a lot.

Designs from 0.8.0 open as before. Designs saved in 0.9.0 need 0.9.0 or newer.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.9.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.8.0

When rules fight, Datum now tells you which one to take out.

- **Take out a rule.** If a rule or size can't work with the others, Datum tries taking each one out and offers only the ones that would settle it, with a **Take out** button each. Sizes come first, because taking out a size is usually what you want. Press one and your change goes through. One undo puts everything back.
- **It says what the size is now.** For example: "Length of line 3 is already 28.2843 because of the other rules, so it can't be 50."
- **Take out the repeat.** An orange rule, which only says what others already do, has its own button.
- **Named sizes** that would break a sketch name the step, and which rule could go. Nothing changes until it works.
- Opening a design clears messages about the one before.

Try the new [L-shaped bracket](https://github.com/JacksonEwald/Datum/blob/main/examples/l-bracket.datum.json), the test part for stage 2. Change `height`, `depth`, `width`, `thickness` or `inside_radius` in Named sizes, and the holes stay centred on their flanges while the rounded inside corner keeps touching both walls. It's drawn lying on its side, which is also the strongest way to print it.

Designs from 0.7.0 open the same, and designs saved in 0.8.0 open in 0.7.0 too.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.8.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.7.0

Three new rules for sketches, and older shapes can become sketches.

- **Touching.** Keep a point on a line or circle, a line touching a circle or arc, or two circles touching. A circle moves to the line rather than growing to reach it, and two circles touch from inside or outside, whichever they do now.
- **Symmetrical.** Pick two points or circles, then a line, and they stay mirrored across it.
- **Centred.** Keep a point or circle in the middle of a line.
- **Make it a sketch.** Click a Rectangle, Circle, Slot, Polygon or Outline in the step list and press the button. You get the same shape as a sketch, fully fixed by rules, with its named sizes. Steps after it, such as a rounded edge, keep working. Undo turns it back.
- Rules about guides now say so, such as "Centred: centre of circle 5 in the middle of guide line 2".

**Fixed**

- A sketch drawn clockwise with an arc in it, such as a shape with rounded ends, was wrongly called "crosses itself".

Try the new [pivot arm](https://github.com/JacksonEwald/Datum/blob/main/examples/pivot-arm.datum.json): change `arm_length` or `big_end` in Named sizes, and the sides still touch both ends.

Designs from older versions still open. Designs saved in 0.7.0 won't open in older versions.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.7.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.6.0

Draw a whole shape as one sketch, and hold it together with rules.

- **Sketch** (press Q). Draw lines, arcs and circles on the ground, or on the face you picked first. Lines join where they meet, and a line that's nearly level or upright is made exactly so.
- **Holes in one go.** A closed shape inside another becomes a hole, so a plate and its holes can be one sketch. Two shapes side by side make two pieces.
- **Rules.** Click something in the sketch, Shift+click to add more, and Datum shows only the rules that fit what you picked: horizontal, vertical, parallel, square, equal, joined, length, width, height, distance, diameter, radius, angle, and X or Y position.
- **Sizes take named sizes and sums**, the same as everywhere else. Change `plate_width` and the sketch reshapes itself.
- **Drag** anything that isn't held in place, and the rest follows its rules.
- **Colours show where you are.** Blue can still move, green is fully fixed, orange is a rule that only repeats others, and red is rules that can't all be true. If a change can't work, nothing moves and Datum names the rules involved.
- **Guide** turns lines into ones that help you draw but never become part of the solid.
- Click **Done** (or press Enter) to put the sketch in your design as one step. To change it later, click it in the list and use **Change the sketch**, or double-click one of its sizes right there.
- Undo works inside the sketch too, and one undo afterwards takes the whole sketch back.

Rectangle, Circle and the other quick shapes are still there, and older designs open the same as before. Designs saved in 0.6.0 won't open in older versions.

Try the new [mounting plate](https://github.com/JacksonEwald/Datum/blob/main/examples/mounting-plate.datum.json): change `plate_width` or `hole_gap` in Named sizes.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.6.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.5.0

Give a size a name, and change it once.

- **Named sizes.** Press N, or open the **Named sizes** tab, and type `wall_thickness = 3`. Then type `wall_thickness` in any size box. When you change it, every step that uses it follows.
- **Sums.** Any size box takes one, such as `case_width - 2 * wall_thickness`. You can use + - * / and brackets. Sizes can use other sizes too.
- **Names finish themselves** while you type, and a misspelled one gets a hint.
- **Click a size in the list** to see what uses it. Renaming a size updates everything that uses it. Deleting one leaves its number behind, so your part stays the same.
- A size shown in blue comes from a sum. Type a plain number over it to set it by hand again.
- If a size can't work for one of your steps, Datum says which step and changes nothing.
- Sizes you type are no longer rounded to 0.01 mm.

The Raspberry Pi 4 case and lid in the [examples folder](https://github.com/JacksonEwald/Datum/tree/main/examples) use named sizes now. Change `wall_thickness` and watch the openings move with the floor.

Designs from older versions still open. Designs saved in 0.5.0 won't open in older versions.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.5.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.4.0

Keep a long list of steps tidy, and measure the part.

- **Name your steps.** Double-click one and type, such as "Screw holes". Clear the name to get the normal one back.
- **Switch steps off and on** with the tick beside them. The part rebuilds as if that step wasn't there, and nothing is lost.
- **Move steps** by dragging them, or with Alt+Up and Alt+Down. If a step can't go there, Datum says which other step is in the way. Right-click a step for everything you can do with it.
- **See what's missing.** If a step needs one that's switched off or deleted, Datum names it and leaves out only the steps that need it. The rest of the part stays.
- **Measure** (press T). Click a corner for its X, Y and Z, a hole for its diameter and radius, or a wall to see how thick it is at that spot. Click a second thing for the distance or angle between them. Holes are measured centre to centre.

The Raspberry Pi 4 case in the [examples folder](https://github.com/JacksonEwald/Datum/tree/main/examples) now has its steps named.

Designs from older versions still open. Designs saved in 0.4.0 won't open in older versions.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.4.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.3.0

Draw with the mouse, and stop making the same thing four times.

- **Draw with the mouse.** Pick Rectangle, Circle or Slot and drag. Then type the exact size if you need one: the typed number always wins. To skip the mouse, press Enter and type everything, like before.
- **Snapping** to ends, middles, centres, crossings and the grid. The grid gets finer as you zoom in. Hold Ctrl to turn snapping off.
- **Lines and arcs** that join into any closed shape, plus **polygons** for nuts and hex parts. Every corner can still be changed by typing.
- **Guide lines** to draw against. Any shape can be a guide too: tick **Guide only**.
- **Repeat** a step in rows or around a circle, and **Mirror** one step or the whole part. Change the original and every copy follows.
- Datum now checks that an STL has no gaps in it before saving. If it can't close them, it tells you instead of saving a bad file.
- Rounding lots of edges and exporting parts with lots of holes are faster.

There's a new example, a motor plate for a NEMA 17 motor, in the [examples folder](https://github.com/JacksonEwald/Datum/tree/main/examples).

Designs from older versions still open. Designs saved in 0.3.0 won't open in older versions.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.3.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.2.0

The case tools. You can now design an electronics case, not only plates.

- **Draw on any flat face.** Click a face, then Rectangle, Circle or Slot. Click empty space first to draw on the ground.
- **Pocket** cuts a shape into the part: to a depth, through one wall, or all the way through.
- **Round** and **Chamfer** the edges you pick. Shift+click picks more than one, and picking a face takes all of its edges.
- **Hollow** empties the part and leaves walls. Pick the side that should be open.
- **Slots**, and holes drilled from any flat face.
- **Export STEP** saves the exact shape for machine shops and other CAD programs.
- Parts are rebuilt in the background, so the window doesn't freeze.
- If a shape is too much for the geometry engine, Datum stays open and tells you which step it was.
- If a step loses the face it was using, it stops and asks you to pick again. It never guesses.

Designs from 0.1.0 still open. Designs saved in 0.2.0 won't open in 0.1.0.

**To update:** click Help → Check for updates. **To install for the first time:** download `Datum-0.2.0-setup.exe` below and run it. If Windows says it protected your PC, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.

## 0.1.0

The first public version.

- Draw rectangles and circles with exact sizes, and pull them into solids.
- Drill one hole or a whole pattern, all the way through or to a depth.
- Click any step to change its sizes later. The whole part updates.
- Undo and redo, save and open designs, and see the part's size and volume.
- Export an STL in millimetres for 3D printing.
- Help → Check for updates.

**To install:** download `Datum-0.1.0-setup.exe` below and run it. Windows may say it protected your PC, because Datum isn't signed. If it does, click **More info**, then **Run anyway**. You need 64-bit Windows 10 or 11.
