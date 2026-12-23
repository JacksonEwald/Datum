# Build log

How Datum is going, one entry per build, newest first: what works now, what went wrong, and what's next. The [plan](plan.md) has the whole road ahead.

To hear about new versions, click **Watch → Custom → Releases** at the top of the [repo](https://github.com/JacksonEwald/Datum).

## 3D: my kit parts

*2026-12-22 · [Datum 0.10.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.10.0)*

![The ESP32 case: OLED window, ultrasonic eyes, joystick, two buttons and an LED on top, the power module's jack and USB in the side](log/3d-esp32-case.png)

I got an ELEGOO ESP32 electronics kit for another project, so I gave Datum its parts. I built this before 3B and 3C because it's the part I actually own. The SG90 sizes live here now, and 3B will reuse them.

**What works now**

Add → Kit part cuts a part's screw holes and openings into a face in one step. There are 32 parts, from the ESP32's USB-C port to the 830-hole breadboard. Each one is a board outline, its screw holes, and the openings for whatever pokes through: the OLED's window, the ultrasonic sensor's eyes, the PIR dome, the joystick, the SG90's body. I can cut just the screw holes or just the openings, turn it, and choose how far it goes: through one wall, all the way, or to a depth. Pockets like the keypad's stop at their own depth.

![The OLED picked: its board outline lights up on the case, and the form says the sizes aren't checked yet](log/3d-kit-part-form.png)

All the sizes are in `datum/kit.py`. They come from common datasheets, so every part says "not checked on my parts yet" until I've measured mine with calipers. The checks cut every part into a plate and compare the volume with my sum by hand. The test case matches by hand too, with a thicker wall and with a printer correction, and Mirror and Repeat can copy a kit part.

**What went wrong**

- **The keypad came out 63 mm³ off my sum.** Its ribbon slot starts inside its own 1 mm pocket, so I'd counted that bit twice. The part was right and my sum was wrong.
- **Same for my first hollow box test:** I forgot the box keeps its top and bottom walls, so the inside is 26 mm tall, not 28.

**What's missing**

- None of the sizes are measured on my real parts yet. ESP32 boards vary the most.
- Most ESP32 boards and the power module have no screw holes, so they get a cradle or wall openings instead of mounts.
- There are no standoffs yet. Boards that screw on need the screw holes plus spacers for now.

## 3A: screw holes

*2026-12-20 · [Datum 0.9.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.9.0)*

![The hole test plate: every screw size and fit, with a countersink, a nut pocket and an insert hole at the back](log/3a-hole-plate.png)

**What works now**

The Holes step knows screws. I pick M2 to M5 and a close, normal or loose fit, and the hole is the ISO 273 size. The same step can be countersunk, have a hex nut pocket where it starts, or be sized for a heat-set insert. Picking an insert also makes the hole 1 mm deeper than the insert, for the plastic it pushes down.

![An M3 hole switched to a heat-set insert: the fit goes, and the depth becomes 6.7 mm](log/3a-insert-form.png)

Edit → Printer correction makes every hole, countersink and nut pocket bigger by the same amount, because printed holes come out small. It's saved in the design and one undo takes it back. I don't have a printer yet, so mine stays at 0 mm until I've printed the [hole test plate](../examples/hole-test-plate.datum.json).

All the sizes are in one place, `datum/hardware.py`. The checks measure the holes from the part itself: every screw and fit, the countersink's 90° cone and top width, the nut pocket's six walls, and the insert depth. The plate's volume matches my sum by hand, with and without a correction, and when its thickness changes.

**What went wrong**

- **The first thin-wall check never fired.** A through hole is cut deeper than the whole part, so comparing the countersink with that depth always passed. It now measures the wall where each hole starts.
- **"It needs more than 3.0 mm"** for a cone 3.05 mm deep. The number is rounded up now, so it reads 3.1.
- **The side panel got wider** because "A flat head (countersunk)" was a long choice. The choices are shorter, and a choice box can't set the panel's width any more.
- **My first test plate had one fit per row,** because a Holes step has one fit. Each hole on the plate is its own step now, which also shows each size in the step list.

**What's missing**

- Nut pockets only go where the hole starts. For a nut on the far side, I drill from that side.
- Nothing is printed yet, so none of the sizes have been tried with a real screw.

## 2C: rules that explain themselves, and the L-shaped bracket

*2026-12-20 · [Datum 0.8.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.8.0)*

![The L-shaped bracket: one side-view sketch pulled out to its width, with two holes on each flange](log/2c-l-bracket.png)

**What works now**

When a rule or size can't work with the others, Datum doesn't just turn them red any more. It tries taking each one out on its own and keeps only the ones that would settle it. Each gets a **Take out** button, with sizes first, because taking out a size is usually what I'd want. Pressing one makes my change after all, and one undo puts everything back. If the size is already set by the others, it says what it is: "Length of line 3 is already 28.2843 because of the other rules, so it can't be 50."

![A size that fights the others, with the rules that could make room for it](log/2c-take-out.png)

Trying each rule takes about a millisecond, so even the mounting plate's 17 rules take around 12 ms. Rules that only repeat others get a **Take out the repeat** button, and a named size that would break a sketch names the step and the rule that could go.

The test part for the whole of stage 2 is the [L-shaped bracket](../examples/l-bracket.datum.json). It's one sketch of its side view: six lines and an arc for the rounded inside corner, which touches both inside walls. It's pulled out to its width and has two holes on each flange, centred on the flat part with sums such as `(thickness + inside_radius + depth) / 2`. It's drawn lying on its side, which is also how I'd print it, so the layers run round the bend instead of across it.

![The bracket after height 60, depth 70, width 40, thickness 5 and inside_radius 8](log/2c-bracket-bigger.png)

The checks change every size, one at a time and then all together, and find the four hole centres from the part itself. They match where the sums say, and the volume matches the sum by hand: the L, plus the fill in the corner, less four holes.

**What went wrong**

- **My first hole check measured the wrong thing.** A hole's curved wall can be split into two halves, and the middle of a half isn't on the hole's axis. The check now finds the circles at each end of the hole and takes the point halfway between.
- **Old messages stayed on screen** after opening a different design, such as "It's a sketch now" from the one before. Opening a design clears them now.
- **Too many suggestions.** For the plate, taking out any of nine rules would work. They're all true, but a list of nine isn't help, so the panel shows four, sizes first, and the rest stay red in the list.

**What's missing**

- When no single rule is to blame, Datum says so, but it can't suggest a pair yet.
- I haven't printed the bracket.

**Stage 2's tools are all out.** It's done when I've changed the bracket's sizes myself. Stage 3, the robotics toolbox, comes after I've answered which printer and which motors I have.

## 2B part 2: touching, symmetrical, centred

*2026-12-20 · [Datum 0.7.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.7.0)*

![The pivot arm: two round ends, sides that touch both, a hole in the middle and two screw holes](log/2b2-pivot-arm.png)

**What works now**

Three new rules. **Touching** keeps a point on a line or circle, a line touching a circle or arc, or two circles touching. **Symmetrical** keeps two points or circles mirrored across a line. **Centred** keeps a point or circle in the middle of a line.

![A circle touching a line, two circles mirrored about a guide, and one centred on it](log/2b2-rules.png)

The test part is a [pivot arm](../examples/pivot-arm.datum.json). It's one sketch: two round ends, two sides that touch both ends, a pivot hole, a hole centred between the ends and two screw holes mirrored about the middle. Its sizes are named, so I can change `arm_length` or `big_end` and the sides still touch both ends. The checks work out its volume by hand, from the shape around two circles less the holes, and it matches to a hundredth of a mm³, before and after the change.

**Make it a sketch** turns an older Rectangle, Circle, Slot, Polygon or Outline into a sketch. It comes out the same shape, fully fixed by rules, with its named sizes. A rectangle gets a small guide circle in its middle, so it stays centred when its width changes. I turned every older shape in all the examples into sketches, and every part came out exactly the same.

![A rectangle turned into a sketch, with the rounded corner after it still in place](log/2b2-made-a-sketch.png)

**What went wrong**

- **A level slot showed as able to move 4 ways when it couldn't.** Where a line touches an arc right at its end, the usual touching maths goes flat, and the solver can't tell the end is stuck. FreeCAD has the same problem and handles it by holding the line square to the arc's radius at that point, so I do that too. A turned slot never showed it, which is why it needed a level one to find.
- **A circle touching a line swelled up to reach it** instead of moving there. Datum now tries keeping circle sizes first.
- **Rounded edges lost track of their faces** when the rectangle under them became a sketch. A rounded face is named after the two sides it joins, sorted, and renaming the sides put them out of order. They're sorted again after renaming.
- **The arm was refused as "crosses itself".** The check expected every side to run the same way round the shape, but arcs always run anticlockwise. That was in 0.6.0 too: a shape with rounded ends drawn clockwise was refused. It's fixed, with a test.
- **The side panel crashed quietly** after Make it a sketch, because the step kept its number but changed kind, and Undo stayed greyed out. It only showed in the log, so the window checks now fail if any error happens out of sight.

**What's missing**

- When rules fight, Datum names them but doesn't say which one to remove.
- Make it a sketch can't carry over a named size for a slot or polygon's turn, or an outline's arc bulge. It says so and changes nothing.
- I haven't printed the arm.

**Next: 2C.**

## 2B part 1: sketches with rules

*2026-12-20 · [Datum 0.6.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.6.0)*

![A mounting plate sketch, green because its rules fix every line, beside its list of rules](log/2b-sketch.png)

**What works now**

A sketch can hold a whole shape: lines, arcs and circles, with holes inside it. I click out the outline, and lines that are nearly level or upright are made exactly so. Then I pick things and add rules: horizontal, vertical, parallel, square, equal, joined, length, width, height, distance, diameter, radius, angle, and X or Y. Datum only offers the rules that fit what's picked. Anything that isn't held in place can be dragged, and the rest follows its rules.

The colours say where the sketch stands. Blue can still move, green is fully fixed, orange is a rule that only repeats others, and red is rules that can't all be true.

![Rules that fight: the sketch stays as it was, and the rules involved turn red](log/2b-clash.png)

The test part is a [mounting plate](../examples/mounting-plate.datum.json) with a cut corner and two holes, all one sketch. Its sizes are named, so changing `plate_width` or `hole_gap` reshapes the plate, and the holes stay where they belong. A simulated mouse and keyboard draw it from nothing, fix it with 12 rules, pull it 5 mm, change its sizes and check the volume against the sum by hand.

![The plate after plate_width went from 80 to 100 and plate_height from 50 to 60](log/2b-plate-changed.png)

**How it works**

The solving is done by planegcs, FreeCAD's sketch solver. It's C++, so like the geometry it runs in its own process: if it crashes, Datum stays open and nothing changes. A sketch keeps where its points ended up, so building the solid never needs the solver. One solve takes about 0.2 ms, which keeps up with dragging.

Some rules have two right answers, such as an arc that could bulge either way. The solver always starts from the shape as it is, and if a corner would still turn inside out, Datum refuses the change.

**What went wrong**

- **A rule that only repeated the others showed up as a clash.** A new rule took today's size rounded to 4 decimal places, which was a hair off the real one. It keeps the exact size now.
- **The angle rule measured the wrong angle.** It went by the way each line was drawn, so a 60° corner read as 120°. Where two lines meet, it now measures the angle inside the corner.
- **On a small screen at 125%, the window stopped fitting.** The sketch panel is tall, and it made the whole window taller than the screen. The other checks caught it. The sketch panel scrolls now.
- **The buttons came back greyed out.** Sketch mode turns off the other tools, and leaving it didn't turn them back on. I saw it in a screenshot, and a check covers it now.
- **The side panel got wider again,** for the same reason as in 2A: the sketch panel's buttons asked for room. They share out the width now.

**What's missing**

- Lines can't be held touching a circle, and nothing can be symmetrical or centred yet.
- An older Rectangle or Outline can't be turned into a sketch yet.
- When rules fight, Datum names them, but it doesn't suggest which one to remove. That's 2C.

**Next: 2B part 2.**

## 2A: named sizes

*2026-12-19 · [Datum 0.5.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.5.0)*

![The Raspberry Pi case beside its list of named sizes, with wall_thickness changed to 3](log/2a-named-sizes.png)

**What works now**

A size can have a name. I type `wall_thickness = 3` once, then use `wall_thickness` in any size box. Sums work too, so the case's length is `board_length + 5 + 2 * wall_thickness`. Change the wall once and everything that depends on it follows.

In 1B I wrote that a thicker floor lifts the posts but not the openings, so the USB ports would end up behind the wall. That's fixed. The case has a size called `board_top`, and every opening is measured from it. Going from 2 mm walls to 3 mm makes the case 96 × 66 × 29 mm, and all eight openings move up with the board.

![A misspelled name in the radius box, and Datum asking if I meant wall_thickness](log/2a-misspelled.png)

Mistakes explain themselves. A misspelled name gets a hint, and what I typed stays there so I can fix it. If a size would break a step, Datum names the step and changes nothing.

A simulated mouse and keyboard tie 18 of the case's sizes to 8 names, change the wall, and measure it. You can open the [case](../examples/raspberry-pi-4-case.datum.json) and its [lid](../examples/raspberry-pi-4-lid.datum.json) and try it.

**How it works**

Each step keeps the sum and the answer. Only the answer goes to the geometry, so nothing there had to change, and renaming a size doesn't rebuild the part. Datum reads the sums itself. Handing them to Python would have been a few lines, but then a design file from someone else could run anything on my computer.

**What went wrong**

- **Picking a suggested name did nothing.** The box showed the full name but still used the half I had typed. The window check caught it.
- **The side panel grew over the 3D view.** A long message on the Named sizes tab stretched the panel to more than half of the window on a small Windows screen. All the checks had passed, and I saw it in a screenshot. Text folds to fit now, and a check makes sure the panel keeps its width.
- **Long sums were cut off in the list.** Every check passed and I only saw it in the screenshot. The picked size shows its whole sum under the list now.

**What's missing**

- Two sizes that only work together have to be changed in the right order. If the first change breaks a step on its own, Datum refuses it.
- Each design has its own sizes. The case and its lid both have a `wall_thickness`, and I have to change it in both.

**Next: 2B, sketches with rules.**

## 1D: history and measuring

*2026-12-19 · [Datum 0.4.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.4.0)*

![The case in Datum, with the distance between two mounting posts measured centre to centre as 58 mm](log/1d-measured.png)

**What works now**

I can measure the part. One click gives a corner's X, Y and Z, a hole's diameter, or how thick a wall is at that spot. Two clicks give the distance or the angle between them. Holes are measured centre to centre, because that's the number I need when something has to bolt on. The answers come from the exact shape, not from the triangles on screen.

![The front wall picked, showing it's 2 mm thick](log/1d-wall.png)

The list of steps is easier to live with too. The case has 30 of them, and "Pocket, Pocket, Pocket" doesn't help me find the USB port. Now I can name steps, switch them off and on, and drag them into a different order.

![The same case with its hollow switched off, and the steps that needed it marked as left out](log/1d-switched-off.png)

When a step needs one that's switched off or deleted, Datum says which. Only the steps that need it are left out. Before this, everything after the broken step stopped.

A step can't be moved above something it needs, and Datum names the one in the way. It knows because every face already remembers which steps made it. That was built in 1B to survive size changes, and it turned out to answer this question as well.

The test part is the Raspberry Pi case again, finished this time. A simulated mouse names its steps, switches some off, moves them around, measures it, then makes the case bigger with thicker walls and measures the new wall.

**What went wrong**

- **Clicking a hole sometimes measured a corner.** Every circle has a hidden point where it starts. Datum took that for a real corner, so it now only counts points where edges meet.
- **The measuring line hid behind walls.** Every check passed, and I only saw it in the screenshot. It's drawn on top of everything now.
- **The window outgrew small screens.** A measurement and a step's sizes together made it taller than the screen, so the last boxes were cut off. I only saw that in a screenshot from the Windows check. The sizes scroll now, and there's a check for it.
- **Two quick changes became one undo.** That's right for holding down an arrow on a size, but not for switching a step off and on. Every name and every switch is its own undo now.

**What's missing**

- Deleting a step and opening the file again forgets the deleted step's name. Datum still says which steps are waiting.
- Measurements can't be kept on the part. They go away when the Measure tool closes.

**Next: finish stage 1 myself.** All the tools for it are here now. I still have to design a case with them, change its size and walls, and open it in my slicer and in FreeCAD. After that comes stage 2, smart sketches.

## 1C: drawing and repeating

*2026-12-17 · [Datum 0.3.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.3.0)*

![A motor plate in Datum, with four screw slots, a long slot in the middle and two nut traps](log/1c-motor-plate.png)

**What works now**

I can draw with the mouse. Drag a rectangle, circle, slot or polygon, or click out any shape from lines and arcs. It snaps to ends, middles, centres, crossings and the grid. The mouse only gets it close: a typed size always wins.

![Drawing half of the plate against a blue guide line, with an arc for the corner](log/1c-drawing.png)

I can also stop making the same thing four times. The four posts in the Raspberry Pi case took eight steps. With **Repeat** it's three: draw one, pull it, repeat it. **Mirror** does the same for the other half of a part.

The test part is a plate for a NEMA 17 motor. Every motor hole is a slot, so the motor can slide 10 mm to tighten a belt. A simulated mouse draws half of the outline against a guide line and mirrors it, then draws one screw slot and repeats it. After that it goes back and changes the early steps to make a bigger plate with its screws further apart. Both halves, all four slots and both nut traps follow, and it's still an exact solid.

![The same plate, bigger, with the screw slots further apart](log/1c-motor-plate-changed.png)

You can open the [motor plate](../examples/nema-17-motor-plate.datum.json) and change it.

**What went wrong**

- **An STL could have a gap in it.** While making random parts I found one where the exact shape was right, but its triangles were missing a piece. That could have been in 0.2.0 too. Now Datum checks that the triangles close up before it saves. If they don't, it makes them another way, and if that doesn't work either it says so instead of saving a bad file.
- **Mirror fell off the toolbar.** There were too many buttons for one row on a small Windows screen. The Windows check's screenshots showed it, so now a check makes sure every button is visible.
- **Rounding a lot of edges was slow.** Datum worked out the list of edges again for every edge. Now it does it once.

**What's missing**

- I haven't printed the plate yet.
- An arc goes through where I click, so getting an exact radius means typing how far it bulges. Radius and other sizes on a drawing come with smart sketches in stage 2.
- An outline's corners are changed by typing. They can't be dragged yet.
- A repeat or mirror can't copy a mirror of the whole part.

**Next: 1D, history and measuring.** Renaming, switching off and reordering steps, and measuring the part.

## 1B: the case tools

*2026-12-17 · [Datum 0.2.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.2.0)*

![A case for a Raspberry Pi 4 in Datum, with rounded corners, mounting posts and cable openings](log/1b-case.png)

**What works now**

Datum can make a case, not only a plate. Click any flat face to draw on it, cut pockets, round or chamfer edges, hollow the part out, and save a STEP file for other CAD programs.

The test part is a case for a Raspberry Pi 4, sized from Raspberry Pi's own drawing. A simulated mouse makes it from nothing in the real window, 30 steps in all. Then it goes back and changes the first few steps: a bigger case with thicker walls. Every post, hole and opening is still there, and it's still an exact solid.

![The same case, longer, taller and with thicker walls](log/1b-case-changed.png)

You can open the [case](../examples/raspberry-pi-4-case.datum.json) and its [lid](../examples/raspberry-pi-4-lid.datum.json) and change them.

**The hard part: remembering a face**

If step 13 drills into the top of a post, and then step 1 changes, which face was it? This is the problem every CAD program fights. Datum names each face by the step that made it and the job it has in that step, then follows the name through every cut and round. If a face is really gone, it stops and asks. It never guesses.

![Datum saying the face a hole used is gone, with a button to move it to the picked face](log/1b-pick-again.png)

**What went wrong**

- **The geometry engine crashed.** Making hundreds of random parts found a few edges that crash OpenCascade itself when they're rounded. That would have closed Datum and lost the design. Now the geometry runs in its own process, so Datum stays open and says which step it was.
- **Slots had confused sides.** A slot's straight side was secretly two halves, so one half was named "left" and the other "right", and rounding it failed.
- **Cutting one wall cut the floor too.** An opening that touched the floor ran along it to the far side of the case. Now it measures the wall first.
- **Some edges were nearly impossible to click.** On a face seen from the side, the face won every time. Now the edge wins.

**What's missing**

- I haven't printed the case yet, so it's only proven on screen.
- Openings are measured from the ground. If the floor gets thicker the posts rise with it, but the openings don't. Named sizes in stage 2 will fix that.
- Shapes are still typed, not drawn with the mouse.
- Hollow doesn't work if the corners are already rounded smaller than the wall. Hollow first, then round.

**Next: 1C, drawing and repeating.** Drawing with the mouse, lines, arcs, polygons, snapping and mirroring.

## 1A: the first printable part

*2026-12-16 · [Datum 0.1.0](https://github.com/JacksonEwald/Datum/releases/tag/v0.1.0)*

![An 80 × 50 × 5 mm plate with four holes in Datum, with the sizes of the holes on the right](log/1a-plate.png)

**What works now**

I can draw a rectangle or circle with exact sizes, pull it into a solid, drill a pattern of holes, and export it for 3D printing. The design is kept as a list of steps, so I can go back to any step and change a number.

My test part was a 60 × 40 mm plate with four 3.4 mm screw holes. I changed it to 80 × 50 mm, moved the holes further apart, and opened the STL in my slicer. It measured right.

If a step can't work, Datum says which one and why. Here I moved the holes 500 mm away from the plate:

![The holes step marked in red, saying it misses the part completely](log/1a-problem.png)

**What went wrong**

- **The invisible box.** In the first Windows test build, you could click the faces of a box that wasn't on screen. Working out what you clicked is maths, and drawing is a separate job, so one can work without the other. Datum was asking for smooth edges that the test machine's old graphics software couldn't do. Now it asks only if they're supported, and an automatic check looks for the box on screen.
- **Faces stopped lighting up.** After changing a part, clicking a face no longer turned it orange. The code that measured the part was throwing away the triangles the 3D view was drawing with.
- **Ctrl+Z undid the wrong thing.** In a size box it undid the typing instead of the last change to the design.

**What's missing**

Shapes are typed, not drawn with the mouse, and everything starts on the ground. There are no rounded edges or hollow parts yet.

**Next: 1B, the case tools.** Sketching on any flat face, pockets, rounded edges, hollow shells and STEP files. That should be enough for a first version of an electronics case.
