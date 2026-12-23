# Datum: the plan

*Written 2026-12-16, last updated 2026-12-20 for Datum 0.9.0.*

*Changed the same day: Datum is now an offline desktop program in Python, not a browser app.*

*Changed 2026-12-17: stage 1 grew to cover a whole electronics case, and smart sketches moved ahead of the robotics toolbox. There are five stages now instead of six.*

## Where it is now

**Datum 0.10.0** (2026-12-22) is public, with a Windows installer and updates from inside the program. On Linux it runs from the code.

| Part | What it added | Status |
|---|---|---|
| 1A | First printable part | Done, 0.1.0 |
| 1B | The case tools | Done, 0.2.0 |
| 1C | Mouse drawing, repeat and mirror | Done, 0.3.0 |
| 1D | Step names, switching off, moving, measuring | Done, 0.4.0 |
| 2A | Named sizes and sums | Done, 0.5.0 |
| 2B part 1 | Sketches with rules | Done, 0.6.0 |
| 2B part 2 | Touching, symmetrical, centred, and turning older shapes into sketches | Done, 0.7.0 |
| 2C | Rules that explain themselves, and the L-shaped bracket | Done, 0.8.0 |
| 3A | Screw holes, countersinks, nut pockets, insert holes, printer correction | Done, 0.9.0 |
| 3D | My ELEGOO kit parts: screw holes and openings | Done, 0.10.0 (built before 3B, its own update) |
| 3B | NEMA 17 and servo mounts, 608 bearing seat | Next, planned as 0.11.0 |
| 3C | The servo mount | Planned, 0.12.0 |
| 4 and 5 | Assemblies, gears | Planned |

**What it can make today:** plates, brackets, motor mounts and electronics cases, where changing one size updates the whole part. Shapes can be drawn as sketches held together by rules, such as the [L-shaped bracket](../examples/l-bracket.datum.json).

**What's still open**

- Stage 1 isn't finished until I've designed my own case with it. See [Next](#next).
- I haven't printed the case, lid or motor plate in the examples. They're only proven on screen.
- Stage 2's tools are all out, and it's done when I've changed the bracket's sizes myself.
- When taking out any single rule isn't enough to settle a fight, Datum says so but can't yet suggest a pair.
- Make it a sketch can't carry over a named size for a slot or polygon's turn, or an outline's arc bulge. It says so and changes nothing.

## The goal

I want to design my own 3D prints, and the kind of parts a robotics or tech engineer makes: brackets, mounts, plates, cases, gears, and later a small robot arm.

Datum won't match Fusion 360 or SolidWorks, and it doesn't need to. It has to do my jobs well, and the robotics toolbox (stage 3) is the part that makes it worth having: pick a real motor, bearing or screw, and Datum makes the mount for it.

**My one design rule:** don't try to beat professional CAD at everything. Make printable mechanical and robotics parts really easy to design.

**Fully offline:** no accounts, no logins, no cloud. Designs are files on my own computer, and the parts library comes with the program. It runs on Linux and Windows.

**Three rules I won't break:**

1. **The step history always survives.** No new tool may flatten the design, drop a step, or leave a step that can't be changed later.
2. **The exact OpenCascade shape is always the real part.** Triangles are only for showing it on screen and for exporting. They never replace it.
3. **Every major feature gets shown on a real mechanical part.** It isn't finished until it has made one, and that part goes in the [build log](build-log.md).

**What I also hold every new tool to:**

- It works with no internet.
- Real hardware comes first: the tools a mechanical or robotics part needs.
- Parts have to be printable, so I think about printing from the start.
- New tools and parts can be added without rewriting the program.
- Nothing that already works gets broken.

**Not in the plan:** buildings, sculpting characters, strength testing, controlling a printer, and several people editing at once. My slicer still turns the STL into printer instructions.

## The big decision: exact shapes

Game models are made of triangles, so a round hole is really a many-sided shape. CAD stores a true circle with an exact diameter. I need the second kind, because motors, bearings and screws only fit when the sizes are right.

The software that does this maths is called a **geometry kernel**. Writing one is a huge job, so I'm using an existing one.

## What it's made of

| Piece | Choice | Why |
|---|---|---|
| Language | Python 3.12 | I'm already learning it, and the CAD libraries for it are strong |
| Geometry kernel | OpenCascade 8, through `cadquery-ocp-novtk` | Free, exact, and the same engine FreeCAD uses |
| Kernel helper | build123d (Apache 2.0) | Makes OpenCascade much easier to use from Python |
| Windows, menus, panels | Qt, through PySide6 | A real desktop program on Linux and Windows |
| 3D view | OpenCascade's own viewer, inside the Qt window | It knows the exact faces and edges, so clicking on one is precise |
| Sketch rules (stage 2) | `planegcs` | FreeCAD's sketch solver, packaged for Python |
| Installer | PyInstaller | Turns it into a program that runs without installing Python |

**Why desktop instead of a browser:** it's offline by nature, there's no big download on each new browser, and it uses the full OpenCascade instead of a cut-down web version. **What I give up:** I can't open it from another device with a link. It runs on the computer I'm sitting at.

**No C++ for now.** The slow maths already happens inside OpenCascade, which is C++. I'd only add my own if I measure something in Python that's too slow.

What I checked on 2026-12-16 (before I started building):

- build123d 0.14.0, PySide6 6.12.1 and planegcs 0.9.6 all support Python 3.12 on Linux and Windows.
- The OpenCascade package is roughly 50 to 70 MB to download. The finished Windows installer is about 102 MB.
- The riskiest piece was OpenCascade's viewer working inside a PySide6 window, so I built that first. It works on Linux and on my Windows computer.
- Qt, OpenCascade and the sketch solver use LGPL licences. Datum has been public since 2026-12-17, under the MIT licence, and the installer includes everyone else's licences. If I ever sell it, I need to read those terms properly first.

## How it works inside

1. **The design is a list of steps.** "Sketch a rectangle 60 × 40, pull it 5 mm, cut a 3.4 mm hole here." The solid is rebuilt from the list. Undo, saving, and changing an early size all come from this, so it has to be there from the first day. OpenCascade doesn't do this part. I build it myself.
2. **A step keeps its settings, never just its result.** A group of M3 holes is saved as "M3, normal fit, 4 holes, 30 × 40 mm apart". Change that to 35 × 45 and all four holes move.
3. **Each step knows which steps it depends on**, so changing one only rebuilds what comes after it.
4. **The maths runs in the background, in its own process**, so the window doesn't freeze, and a crash inside OpenCascade can't close Datum.
5. **Triangles are only for showing and for STL.** The exact shape is always the real one.
6. **Everything is in millimetres inside.** Inches are only a way to type and show sizes.
7. **A sum never reaches the geometry.** A step keeps its sum and its answer, and only the answer is used to build the part. Datum reads sums itself instead of running them as Python, so a design file can't run code.
8. **Rules stay separate from the window.** The step list and the geometry never touch Qt, so they can be tested without a screen. This is also what keeps stage 1 from being thrown away later.

A saved design is a small readable text file (`.datum.json`) with a version number, so old files can still open after the format changes.

## The stages

Each stage has a real test part, and it's done when I've made that part with it myself. Every build needs its own "begin build". Stage 1 is too big for one build, so it's split into parts.

### Stage 1: a solid set of modelling tools

**1A, first printable part: done in 0.1.0**

- 3D view with orbit, pan, zoom, a grid, and top/front/side buttons
- Rectangles and circles on the ground, with typed sizes and positions
- Pull a sketch into a solid
- Round holes, all the way through or to a depth, one at a time or as a rectangle pattern
- The step list: click a step, change its sizes, and the part rebuilds
- A step that can't work is marked, with the reason, and the last good part stays on screen
- Overall size and volume
- Undo, redo, save, open, and export STL

The test part was a 60 × 40 × 5 mm plate with four 3.4 mm holes. I changed it to 80 × 50 mm and it measured right in my slicer.

**1B, the case tools: done in 0.2.0**

- Sketch on any flat face of the part, and drill holes from one
- Pockets: cut a rectangle, circle or slot into the part, to a depth or all the way through
- Rounded edges and chamfers
- Hollow shells with a wall thickness I choose
- Slow rebuilds run in the background
- STEP export, for machine shops and other CAD programs

Shown on: a case for a Raspberry Pi 4, in [examples](../examples). Openings stay where they were drawn, measured from the ground, so thicker floors don't lift them. Named sizes (2A) tie sizes like those together now.

**1C, drawing and repeating: done in 0.3.0**

- Draw with the mouse as well as typing: lines, arcs, polygons and slots
- Snap to ends, centres and crossings
- Construction lines, which guide a sketch but don't become part of it
- Mirror, and repeat in rows and circles

Shown on: a [NEMA 17 motor plate](../examples/nema-17-motor-plate.datum.json) with slotted holes, so the motor can slide to tighten a belt.

**1D, history and measuring: done in 0.4.0**

- Rename steps, switch them off and on, and reorder them where that's possible
- Show clearly when a step depends on something that's gone
- Measure point to point, diameter, radius, angle and wall thickness, and read the X, Y and Z of a point

Shown on: the [Raspberry Pi 4 case](../examples/raspberry-pi-4-case.datum.json), with its steps named, reworked and measured.

**Test part for the whole stage:** an electronics case with a hollow inside, mounting posts, screw holes, cable openings and rounded edges.

**Done when:** I design the case, change its outside size and wall thickness, and everything follows. Saving and reopening keeps every step, the STL opens in my slicer at the right sizes, and the STEP file opens in FreeCAD.

### Stage 2: smart sketches

Too big for one build, so it's split into three.

**2A, named sizes: done in 0.5.0**

- Named sizes, such as `wall_thickness = 3`, `mount_spacing = 40` and `case_width = 100`. Changing one updates every step that uses it.
- Sums in any size box, such as `case_width - 2 * wall_thickness`
- Clear messages for a misspelled name, sizes that go round in a circle, and a size a step can't use

Shown on: the [Raspberry Pi 4 case](../examples/raspberry-pi-4-case.datum.json), where the posts and openings now follow the floor.

**2B, sketches with rules: done in 0.6.0 and 0.7.0**

One sketch holds a whole shape, and the shape keeps its rules when a size changes. I draw it roughly, add rules and sizes, and drag whatever isn't fixed yet. A closed shape inside another becomes a hole. It's split into two releases, so I can try the new way of drawing before the harder rules go in.

*Part 1: done in 0.6.0*

- A sketch mode: start it on the ground or a flat face, draw, then click Done
- Several joined outlines in one sketch
- Shape rules: joined, horizontal, vertical, parallel, square, equal
- Size rules: length, width, distance between things, diameter, radius, angle, and X and Y position. Named sizes and sums work in all of them
- Dragging anything that can still move
- Colours: blue can still move, green is fully fixed, orange repeats another rule, red can't work

Shown on: the [mounting plate](../examples/mounting-plate.datum.json), one sketch with a cut corner and two holes. Changing its named sizes reshapes it, and the holes stay where they belong.

*Part 2: done in 0.7.0*

- Shape rules: touching, symmetrical, centred
- Turning an older shape into a smart sketch: Rectangle, Circle, Slot, Polygon and Outline. It comes out fully fixed, its named sizes come along, and steps after it are told the new names of its sides

Shown on: the [pivot arm](../examples/pivot-arm.datum.json), two round ends joined by sides that touch both, a hole centred between them, and two screw holes mirrored about the middle. Changing `arm_length` or `big_end` reshapes it, and the sides still touch both ends.

The quick shapes stay, and older designs still open. The solver is `planegcs`, FreeCAD's sketch solver, and it runs in its own process like the geometry, so a crash in it can't close Datum.

**2C, rules that explain themselves: done in 0.8.0**

- When rules fight, Datum tries taking each one out and offers only the ones that would settle it, sizes first, with a **Take out** button each. One undo brings everything back
- If a size is already set by the other rules, it says what it is now
- A rule that only repeats others gets a **Take out the repeat** button
- A named size that would break a sketch names the step, and which rule could go
- The L-shaped bracket

Shown on: the [L-shaped bracket](../examples/l-bracket.datum.json), one side-view sketch with a rounded inside corner that touches both walls, pulled out to its width, with two holes centred on each flange. It's drawn lying on its side, which is also the strongest way to print it.

**Test part for the whole stage:** an L-shaped bracket with mounting holes, a rounded inside corner, and a height, width and thickness I can change.

**Done when:** I change the bracket's sizes, and the holes and rounded corner stay where they belong. The checks already do this with every size: the hole centres and the volume match the sums by hand. What's left is trying it myself.

### Stage 3: robotics toolbox

Too big for one build, so it's split into four: three like stage 2, plus my kit parts as their own update. I had no printer or motors when I planned it, so it starts with the most common parts and standard sizes.

**3A, screw holes: done in 0.9.0**

- The Holes step has a screw choice: M2, M2.5, M3, M4 or M5, with a close, normal or loose fit. The hole size comes from the ISO 273 table below
- Countersunk holes for flat-head screws, and hex nut pockets where the hole starts. If the wall is too thin for the head or the nut, Datum says how thick it needs to be
- Heat-set insert holes for M2 to M5. Picking one makes the hole 1 mm deeper than the insert
- Edit → Printer correction, saved in the design: every hole, countersink and nut pocket gets that much bigger. It's 0 mm until I have a printer, and a new design keeps the one I had open
- The [hole test plate](../examples/hole-test-plate.datum.json): every screw size front to back, close, normal and loose left to right, and an M3 countersink, nut pocket and insert hole along the back

All the sizes are in `datum/hardware.py`. The heads, nuts and inserts are the common kinds (ISO 10642 and ISO 14581 heads, ISO 4032 nuts, the usual short inserts), so I'll check them against the real ones when I buy them.

**3B, motors and bearings: planned as 0.11.0, next**

- NEMA 17 mount: four M3 holes 31 mm apart, and the opening for the motor's centre boss
- SG90 and MG996R servo cutouts with their screw holes
- A 608 bearing seat (8 mm bore, 22 mm outside, 7 mm wide) with a press fit

**3C, the servo mount: planned as 0.12.0**

- The test part below, made only with the toolbox, and the build log entry that finishes stage 3

**3D, my kit parts: done in 0.10.0, its own update**

Built before 3B and 3C (my call), because these are parts I own. Add → Kit part, sizes in `datum/kit.py`, test part [esp32-kit-panel](../examples/esp32-kit-panel.datum.json). The SG90 sizes are defined here and 3B reuses them. The plan as I wrote it:

I've got an ELEGOO ESP32 electronics kit now (for another project), so Datum should know its parts. Each one gets a footprint: its board outline, its mounting holes, and the opening for whatever has to poke through or be seen. Picking a part on a face makes those holes and openings in one step, and they follow the part's named sizes like everything else.

Boards and modules:

- ESP32 dev board (with the USB-C port opening on the side)
- 0.96 inch OLED display (screen window plus its four holes)
- GY-6500 motion sensor
- Breadboard power supply module (with the barrel jack and USB openings)
- ULN2003 stepper driver board
- RC522 RFID reader
- 5V relay module
- L293D and 74HC595 chips (16-pin DIP spacing, for perfboard or a socket)

Motors:

- 28BYJ-48 stepper (the small one that comes with the ULN2003): body, two mounting ears, offset shaft
- SG90 servo (shares its sizes with 3B)
- Small DC motor with the fan blade (130 size), plus room for the blade to spin

Sensors and inputs:

- Ultrasonic distance sensor (two round eye openings)
- HC-SR501 PIR sensor (round dome opening; its two adjusting knobs turned out to be on the back, so they need none)
- DHT11 temperature and humidity sensor
- IR receiver
- Joystick module (round opening big enough for the stick to tilt)
- Membrane keypad (flat pocket and the ribbon cable slot)
- Push buttons, 10K potentiometer (panel hole for the shaft)
- Photoresistors, thermistor, tilt switch (small round or slot holes)

Displays and outputs:

- One-digit and four-digit 7-segment displays (display windows)
- 5 mm LEDs and the RGB LED (a hole with a press fit)
- Active and passive buzzers (round hole and sound holes)

Other:

- The breadboard, as a pocket it sits in

Left out on purpose: resistors, diodes, transistors, wires, the USB cable and the 9V connector. Nothing gets designed around them.

Kit modules differ from the datasheet drawings, and ELEGOO's ESP32 board size especially varies. So every size starts from the common datasheet, gets marked "not checked yet", and I'll measure my real parts with my calipers. A part only loses that mark once I've measured it.

**Test part:** a front panel for an ESP32 project: OLED window, ultrasonic eyes, two buttons, an LED and the joystick, with the ESP32 and power module mounted behind it.

**Done when:** the panel builds from the parts list alone, every part's size matches what I measured, and later a print fits the real parts without filing.

Each part needs its own "begin build", and gets the same testing as stage 2: tests, window checks on both screen sizes, the Windows trial and a look at the screenshots before it's released.

Starting sizes for screw clearance holes (ISO 273, in mm):

| Screw | Close | Normal | Loose |
|---|---|---|---|
| M2 | 2.2 | 2.4 | 2.6 |
| M2.5 | 2.7 | 2.9 | 3.1 |
| M3 | 3.2 | 3.4 | 3.6 |
| M4 | 4.3 | 4.5 | 4.8 |
| M5 | 5.3 | 5.5 | 5.8 |

Printed holes usually come out a little small, and every printer is different. I'll print one test piece with a range of holes, measure it, and type the difference into Datum once. Inserts and servos vary by maker, so those sizes get checked against the real part or its datasheet.

**Test part:** a servo mount.

**Done when:** I print it and a real servo and its screws fit without drilling or filing. Until I have a printer and a servo, the checks prove it on screen: every size matches the datasheet.

### Stage 4: assemblies

- Several parts in one design
- Import STEP files of real motors, bearings and boards
- Joints that turn or slide, with limits
- A check for parts that run into each other

**Test part:** a small two-joint robot arm, moved through its full range with no collisions.

### Stage 5: gears and print checks

- A gear maker: number of teeth, tooth size, bore, and a little clearance
- Warnings for thin walls and steep overhangs
- 3MF export. STL doesn't store units and 3MF does. I still need to check what build123d offers for this.

**Test part:** two printed gears that turn together smoothly.

## What could go wrong

| Risk | What I'll do |
|---|---|
| **Steps losing their face.** If step 5 rounds "that edge" and I change step 2, the program can lose track of which edge I meant. Every CAD program fights this, and it's the hardest problem here. | **Solved in 1B.** Each face is named by the step that made it and its job in that step, and an edge is where two named faces meet. The names are carried through every cut and round. If Datum isn't sure, it stops and asks me to pick again. It never guesses. |
| **A sketch flipping.** Some rules have two right answers, such as an arc that could bulge either way. | **Done in 2B:** the solver starts from the shape as it is now, and if a corner or arc would still turn inside out, nothing changes |
| **Touching where two things meet.** A line touching an arc right at its end leaves the solver unsure how free the sketch is. | **Done in 2B part 2:** where they share an end, the line is held square to the arc's radius there instead, the way FreeCAD does it |
| **Later steps losing a face** when an older shape becomes a sketch, because its sides get new names | **Done in 2B part 2:** steps after it are told the new names. Every older shape in the examples turns into a sketch and the parts come out the same |
| **Dragging feeling slow** once a sketch has rules | **Measured in 2B:** one solve takes about 0.2 ms, so it keeps up with the mouse |
| **Rounded edges failing** on tricky shapes | Show which step failed and keep the last good part on screen |
| **Slow rebuilds** on big parts | Save the result after each step, only redo what changed, and work in the background |
| **OpenCascade crashing** on awkward shapes, which it really does | The geometry runs in its own process. If it crashes, Datum stays open and names the step |
| **The 3D view not working inside Qt** on some computers | Prove it first at the start of stage 1, on Linux and on Windows. **Done, it works on both.** |
| **Trying to build everything** | One stage at a time, and no next stage until the test part is made |

## Testing

- Every new tool is checked against the first two rules: change an early step after using it, save and reopen, and the part must still be an exact solid with every step editable.
- Automatic checks on the geometry without a screen: the stage 1 plate's volume should match the sum done by hand, 60 × 40 × 5 minus four holes.
- Window checks for drawing, undo, and saving.
- The real test is always the printed part and a pair of calipers.

## While it's being built

I'll try Onshape or FreeCAD for an hour or two and write down what I like and what annoys me. Onshape's free plan makes designs public, so nothing private goes there.

## Decided

- **I design on a Windows computer**, so Windows comes first. Linux is where the code is written and tested.

**How it gets to my Windows computer:** a Windows program has to be packaged on Windows, and the lab is Linux. So GitHub packages it on one of its own Windows machines, then installs, checks, updates and uninstalls it before publishing. I click Help → Check for updates. Windows may warn me the first time because the program isn't signed.

The lab can test the geometry, the step list and saving. GitHub's Windows machines check the window and take screenshots. Only I can check it on my real computer, so every release gets opened there too.

## Questions for me

1. Which 3D printer and slicer am I using? **Answered 2026-12-20: neither yet.** So stage 3 starts from standard sizes: the ISO 273 clearance holes above, and a printer correction of 0 mm that I can set once I have a printer and have printed the test piece. The biggest part size isn't limited for now. To check STL files before then, I can use a free slicer such as PrusaSlicer with any printer picked. It doesn't need a real printer.
2. Which servos, motors or boards do I already have? **Answered 2026-12-20: none yet.** So the toolbox starts with the most common hobby parts: the NEMA 17 stepper, SG90 and MG996R servos, the 608 bearing, and M2 to M5 screws. Their sizes come from common datasheets, and I'll check them against the real parts when I buy them.

Both are answered, so nothing blocks stage 3.

## Next

Finish stage 1 myself: design a case in Datum, change its outside size and wall thickness, and open the STL in my slicer and the STEP file in FreeCAD.

Then change the L-shaped bracket's sizes myself to finish stage 2.

When I have a printer, print the hole test plate, try an M3 screw in each hole, and set Edit → Printer correction.

Measure my kit parts with the calipers (board outline, hole spacing and hole size for each module) and put the real sizes in `datum/kit.py`, so each one can be marked checked.

The next build is 3B: the NEMA 17 mount, the MG996R servo cutout (the SG90 is already in from 3D), and the 608 bearing seat.
