# Datum: the plan

*Written 2026-12-16. Stage 1 is done: my test plate measured 80 × 50 × 5 mm in my slicer.*

*Changed the same day: Datum is now an offline desktop program in Python, not a browser app.*

## The goal

I want to design my own 3D prints, and the kind of parts a robotics or tech engineer makes: brackets, mounts, plates, cases, gears, and later a small robot arm.

Datum won't match Fusion 360 or SolidWorks, and it doesn't need to. It has to do my jobs well, and the robotics toolbox (stage 3) is the part that makes it worth having.

**My one design rule:** don't try to beat professional CAD at everything. Make printable mechanical and robotics parts really easy to design.

**Fully offline:** no accounts, no logins, no cloud. Designs are files on my own computer, and the parts library comes with the program. It runs on Linux and Windows.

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
| Sketch rules (stage 4) | `planegcs` | FreeCAD's sketch solver, packaged for Python |
| Installer | PyInstaller | Turns it into a program that runs without installing Python |

**Why desktop instead of a browser:** it's offline by nature, there's no big download on each new browser, and it uses the full OpenCascade instead of a cut-down web version. **What I give up:** I can't open it from another device with a link. It runs on the computer I'm sitting at.

**No C++ for now.** The slow maths already happens inside OpenCascade, which is C++. I'd only add my own if I measure something in Python that's too slow.

What I checked on 2026-12-16 (package listings only, I haven't installed or run anything):

- build123d 0.14.0, PySide6 6.12.1 and planegcs 0.9.6 all support Python 3.12 on Linux and Windows.
- The OpenCascade package is roughly 50 to 70 MB to download, so the finished program will be a few hundred MB.
- **Not proven yet:** OpenCascade's viewer working inside a PySide6 window on my machines. That's the riskiest piece, so it's the first thing I build.
- Qt, OpenCascade and the sketch solver use LGPL licences. Fine for personal use. If I ever share or sell Datum, I need to read those terms properly first.

## How it works inside

1. **The design is a list of steps.** "Sketch a rectangle 60 × 40, pull it 5 mm, cut a 3.4 mm hole here." The solid is rebuilt from the list. Undo, saving, and changing an early size all come from this, so it has to be there from the first day. OpenCascade doesn't do this part. I build it myself.
2. **A step keeps its settings, never just its result.** A group of M3 holes is saved as "M3, normal fit, 4 holes, 30 × 40 mm apart". Change that to 35 × 45 and all four holes move.
3. **Each step knows which steps it depends on**, so changing one only rebuilds what comes after it.
4. **Slow maths should run in the background**, so the window doesn't freeze. Not done yet: stage 1 parts rebuild quickly, and big hole patterns only show a busy cursor (100 holes take about a second on my slow lab computer). Stage 2 needs this.
5. **Triangles are only for showing and for STL.** The exact shape is always the real one.
6. **Everything is in millimetres inside.** Inches are only a way to type and show sizes.
7. **Rules stay separate from the window.** The step list and the geometry never touch Qt, so they can be tested without a screen. This is also what keeps stage 1 from being thrown away later.

A saved design is a small readable text file (`.datum.json`) with a version number, so old files can still open after the format changes.

## The stages

Each stage is its own build with its own "begin build". A stage is done when I've made its test part with it myself.

### Stage 1: first printable part

**Part A, the proof:** a Qt window showing one OpenCascade box that I can spin and click a face on. If that doesn't work well on my machines, I change the 3D view before building anything on top of it.

**Part B, the real thing:**

- 3D view with orbit, pan, zoom, a grid, and top/front/side buttons
- Sketch rectangles and circles on the flat ground plane, with typed sizes and positions
- Pull a sketch into a solid
- Cut round holes, all the way through or to a depth, one at a time or as a rectangle pattern
- The step list on screen: click a step, change its sizes, and the part rebuilds
- Measure the part's overall size and volume
- Undo, redo, save, open, and export STL

**Test part:** a 60 × 40 × 5 mm plate with four 3.4 mm holes, spaced 30 × 25 mm.

**How it's tested:** a simulated mouse and keyboard makes this exact plate in the real window, changes it, exports it and opens it again, on Linux and on the packaged Windows program.

**Still missing on purpose:** shapes are typed, not drawn with the mouse, and everything starts on the ground.

**Done when:** I change the plate to 80 × 50 mm and the holes to 45 × 35 mm apart, everything updates, the STL opens in my slicer at exactly those sizes, and saving and reopening gives the same part.

### Stage 2: fuller parts

- Sketch on any flat face of the part
- Rounded edges, chamfers, and hollow shells
- Mirror, and repeat in rows and circles
- STEP export, for machine shops and other CAD programs
- Named sizes, such as `wall = 3`, used in several places

**Test part:** an L-shaped bracket with holes and a rounded inside corner.

**Done when:** I change the bracket's width, the holes and rounded corner stay correct, and the STEP file opens in FreeCAD.

### Stage 3: robotics toolbox

- Screw holes M2 to M5: clearance, countersunk, and nut pockets
- Heat-set insert holes
- Bearing seats, starting with the 608 (8 mm bore, 22 mm outside, 7 mm wide)
- Motor mounts: NEMA 17 (31 mm hole spacing) and common hobby servos
- A fit setting, and a correction for my own printer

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

**Done when:** I print it and a real servo and its screws fit without drilling or filing.

### Stage 4: smart sketches

- Lines and arcs, not only rectangles and circles
- Rules: parallel, square, equal, centred, touching, and fixed distances
- Colours that show whether a sketch is fully fixed or can still move
- Clear messages when two rules fight each other

**Test part:** a motor plate whose hole pattern stays centred when the plate changes size.

### Stage 5: assemblies

- Several parts in one design
- Import STEP files of real motors, bearings and boards
- Joints that turn or slide, with limits
- A check for parts that run into each other

**Test part:** a small two-joint robot arm, moved through its full range with no collisions.

### Stage 6: gears and print checks

- A gear maker: number of teeth, tooth size, bore, and a little clearance
- Warnings for thin walls and steep overhangs
- 3MF export. STL doesn't store units and 3MF does. I still need to check what build123d offers for this.

**Test part:** two printed gears that turn together smoothly.

## What could go wrong

| Risk | What I'll do |
|---|---|
| **Steps losing their face.** If step 5 rounds "that edge" and I change step 2, the program can lose track of which edge I meant. Every CAD program fights this, and it's the hardest problem here. | Remember an edge by which step made it and where it sits, not by its number. If Datum isn't sure, it stops and asks me to pick again. It never guesses. |
| **Rounded edges failing** on tricky shapes | Show which step failed and keep the last good part on screen |
| **Slow rebuilds** on big parts | Save the result after each step and only redo what changed |
| **The 3D view not working inside Qt** on some computers | Prove it first (stage 1, part A), on Linux and on Windows |
| **Trying to build everything** | One stage at a time, and no next stage until the test part is made |

## Testing

- Automatic checks on the geometry without a screen: the stage 1 plate's volume should match the sum done by hand, 60 × 40 × 5 minus four holes.
- Window checks for drawing, undo, and saving.
- The real test is always the printed part and a pair of calipers.

## While it's being built

I'll try Onshape or FreeCAD for an hour or two and write down what I like and what annoys me. Onshape's free plan makes designs public, so nothing private goes there.

## Decided

- **I design on a Windows computer**, so Windows comes first. Linux is where the code is written and tested.

**How it gets to my Windows computer:** a Windows program has to be packaged on Windows, and the lab is Linux. The plan is for GitHub to package it on one of its own Windows machines, and I download the installer and run it. Windows may warn me the first time because the program isn't signed.

The lab can test the geometry, the step list and saving. Only I can check the 3D view on my real computer, so part A ends with me opening it there.

## Questions for me

1. Which 3D printer and slicer am I using? This sets the maximum part size and the hole correction.
2. Which servos, motors or boards do I already have? The toolbox should start with those.

Neither blocks stage 1.

## Next

Stage 2: rounded edges, hollow shells, sketching on any face, and STEP files.
