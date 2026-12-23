# Datum

A free, offline CAD program for designing 3D prints and robotics parts.

![Making a plate with four holes in Datum, then changing its size](docs/demo.gif)

Draw a shape with the mouse or exact sizes, pull it into a solid, cut, round and hollow it, and export it for 3D printing. Every step stays editable, so changing one size updates the whole part.

**It's early.** Datum makes plates, brackets, motor mounts, and cases for electronics today. Sizes can have names, so changing `wall_thickness` once changes it everywhere, and a sketch can hold itself together with rules such as level, parallel and equal. A robotics toolbox with screw, bearing and motor mounts comes later.

- **Offline:** no account and no cloud. It only goes online when you click **Check for updates**.
- **Exact:** it uses Open CASCADE, the same geometry engine as FreeCAD, so a 3.4 mm hole is a true circle.
- **Yours:** designs are small readable files on your own computer.

## Install

1. Download the **setup.exe** file from the [newest release](https://github.com/JacksonEwald/Datum/releases/latest).
2. Run it. You don't need an administrator password.
3. If Windows says it protected your PC, click **More info**, then **Run anyway**. It says that because Datum isn't signed, which costs money every year.

You need 64-bit Windows 10 or 11. On Linux, run it from the code (below).

## Making a part

1. **Sketch** draws a whole shape at once: lines, arcs and circles, with any holes inside it. Click things to add rules such as horizontal, parallel, touching or a length, and the sketch turns green when nothing can move. See [below](#sketches-with-rules).
2. Or pick **Rectangle**, **Circle**, **Slot** or **Polygon** and drag on the ground. **Make it a sketch** turns one of these into a sketch later, with the same shape and sizes. To draw on the part, click one of its flat faces first. Then type the exact sizes on the right. Enter places a shape without the mouse.
3. **Line** and **Arc** make any other shape, one corner at a time. Click the first corner again to finish. A **Guide** is a line to draw against that never becomes part of the solid.
4. **Pull** turns the shape into a solid. **Pocket** cuts it into the part instead.
5. **Holes** drills one hole, or a pattern: 2 columns and 2 rows makes four. Pick a **screw** from M2 to M5 and the hole is the right size for it, with a close, normal or loose fit. It can also be **countersunk** for a flat head, have a **nut pocket**, or be sized for a **heat-set insert**. Printed holes come out a little small, so **Edit → Printer correction** makes every hole bigger by the amount you measure.
6. **Repeat** copies a step in rows or around a circle. **Mirror** makes the other half of the part, or of one step.
7. **Round** and **Chamfer** work on the edges you click. Shift+click picks more than one, and picking a face takes all of its edges.
8. **Hollow** empties the part. Click the side that should be open first.
9. Click any step in the list to change its sizes. The whole part updates. Double-click a step to name it, untick it to switch it off, and drag it to move it.
10. **Measure** gives the size of what you click, or the distance or angle between two things. Click a wall to see how thick it is there.
11. **Named sizes** keep sizes together. Press N, type `wall_thickness = 3`, then use `wall_thickness` in any size box, or a sum such as `2 * wall_thickness`. Change it once and every step that uses it follows.
12. **Export STL** saves it for the slicer, in millimetres. **File → Export STEP** saves the exact shape for other CAD programs.

### Sketches with rules

Press **Sketch** (Q), then click out the shape with **Line**, **Arc** or **Circle**. Click a line or point to pick it, and Shift+click to pick more. Datum shows only the rules that fit what you picked. A rule with a size asks for it straight away, and you can type a named size or a sum.

| Colour | Means |
|---|---|
| Blue | Can still move. Drag it to see how |
| Green | Fully fixed by its rules |
| Orange | A rule that only repeats what others already say |
| Red | Rules that can't all be true. Nothing changed |

Three rules hold things in place against each other:

| Rule | Pick | What it holds |
|---|---|---|
| Touching | A point and a line or circle, a line and a circle or arc, or two circles | The point stays on it, or they touch. Circles touch from inside or outside, whichever they do now |
| Symmetrical | Two points or circles, and a line | They stay mirrored across the line |
| Centred | A point or circle, and a line | It stays in the middle of the line |

If a rule or size fights the others, they turn red and Datum says why, such as *"Length of line 3 is already 28.28 because of the other rules"*. It tries taking out each one and offers only those that would settle it, with a **Take out** button each. One undo puts everything back. An orange rule that only repeats others has a **Take out the repeat** button.

Press **Done** or Enter to put it in the design. A closed shape inside another becomes a hole.

Drew it with Rectangle or another quick shape? Click the step and press **Make it a sketch**. The shape stays the same, held by rules, and its named sizes come along. Steps after it, such as a rounded edge, keep working.

Building with the ELEGOO ESP32 kit? Add → **Kit part** cuts the screw holes and openings for any of its 32 parts in one step. Open the [ESP32 case](examples/esp32-kit-panel.datum.json) to see it. The sizes come from datasheets, so measure your own parts first.

Got a printer? Print the [hole test plate](examples/hole-test-plate.datum.json) first: every screw size and fit, plus a countersink, a nut pocket and an insert hole. Measure it, then set the printer correction.

Want something to take apart? Open the [L-shaped bracket](examples/l-bracket.datum.json) and change `height`, `depth` or `thickness`: the holes stay centred on their flanges. Or the [pivot arm](examples/pivot-arm.datum.json), with round ends that the sides touch, and change `arm_length` or `big_end`. Or the [mounting plate](examples/mounting-plate.datum.json), a sketch held together by rules, or the [Raspberry Pi 4 case](examples/raspberry-pi-4-case.datum.json) and its [lid](examples/raspberry-pi-4-lid.datum.json) and change `wall_thickness` in both, or the [NEMA 17 motor plate](examples/nema-17-motor-plate.datum.json). The case is sized from Raspberry Pi's own drawing. I haven't printed any of them yet.

If a step can't work, Datum says which one and why, and keeps the last good part on screen. If a step needs one that's switched off or deleted, only the steps that need it are left out.

| Do this | What happens |
|---|---|
| Left drag | Spin |
| Right or middle drag | Slide |
| Wheel | Zoom towards the mouse |
| Click a face or edge | Pick it and show its size |
| Shift+click | Pick more than one |
| 1, 2, 3, 4 | Home, Top, Front and Right views |
| Q | Sketch with rules |
| L, A, C, G in a sketch | Line, arc, circle, guide |
| Delete, Enter, Esc in a sketch | Delete what's picked, done, stop drawing |
| R, C, S, G | Rectangle, Circle, Slot, Polygon |
| L, A, D | Line, Arc, Guide |
| Ctrl while drawing | No snapping |
| Enter, Esc, Backspace while drawing | Finish, stop, take back a click |
| P, K, H | Pull, Pocket, Holes |
| F, B, W | Round, Chamfer, Hollow |
| E, M | Repeat, Mirror |
| T | Measure |
| N | Named size |
| Double-click or F2 on a step | Name it |
| Alt+Up, Alt+Down on a step | Move it |
| Ctrl+Z, Ctrl+Y | Undo, redo |
| Ctrl+S, Ctrl+E, Ctrl+Shift+E | Save, export STL, export STEP |

## Why I'm making it

Someone building a small robot shouldn't have to look up hole sizes and learn a huge program to make a motor bracket. Datum won't match professional CAD, and it isn't trying to. I want it to make printable mechanical parts really easy to design.

A *datum* is the reference point or surface that engineers measure everything else from.

## Stages

| Stage | What it adds | Test part | Status |
|---|---|---|---|
| 1 | Modelling tools: sketch, pull, holes, pockets, rounded edges, shells and STEP, mouse drawing, mirroring, measuring | Electronics case, motor plate | **All the tools are out** (0.4.0). It's done when I've designed a case with them myself |
| 2 | Smart sketches: rules that hold a sketch together, and named sizes | L-shaped bracket | **All the tools are out** (0.8.0): named sizes, sketches with rules, and help when rules fight. It's done when I've changed the bracket myself |
| 3 | Robotics toolbox: screws, inserts, bearings, motors, fits | Servo mount | **Screw holes, nut pockets, inserts and printer correction** (0.9.0) are out. Motors and bearings are next |
| 4 | Assemblies: several parts, joints, collision checks | Two-joint robot arm | Planned |
| 5 | Gears and print checks | Gear pair that turns | Planned |

**Follow along:** the [build log](docs/build-log.md) has an entry for each build, with screenshots and what went wrong. The full plan, with the problems I expect, is in [docs/plan.md](docs/plan.md).

Found a bug or have an idea? [Open an issue](https://github.com/JacksonEwald/Datum/issues).

## Working on it

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m datum
.venv/bin/python -m pytest tests
.venv/bin/python -m datum --selftest check-output
```

| File | What it does |
|---|---|
| `datum/model.py` | The list of steps, undo, and saving |
| `datum/hardware.py` | Sizes of screws, nuts and inserts |
| `datum/sums.py` | Works out sums such as `2 * wall_thickness` |
| `datum/solver.py` | Keeps a sketch's rules true, using FreeCAD's sketch solver in its own process |
| `datum/sketch_edit.py` | Drawing in a sketch, adding rules, deleting |
| `datum/convert.py` | Make it a sketch: an older shape as a sketch with rules, and new names for its sides |
| `datum/sketch_mode.py`, `datum/sketch_panel.py` | Sketch mode: the mouse, the colours and the side panel |
| `datum/build.py` | Turns the steps into a solid, and writes STL files |
| `datum/draw.py`, `datum/sketcher.py` | Drawing with the mouse, and snapping |
| `datum/mesh.py` | Checks an STL for gaps |
| `datum/naming.py` | Remembers which face is which, so later steps survive a change |
| `datum/engine.py`, `datum/rebuild.py` | Runs the geometry in its own process, in the background |
| `datum/measure.py` | The Measure tool: points, holes, walls, distances and angles |
| `datum/geometry.py` | Describes picked faces, and where drawings sit |
| `datum/update.py`, `datum/updater_ui.py` | Help → Check for updates |
| `datum/panel.py`, `datum/size_box.py` | The step list and size boxes |
| `datum/sizes_panel.py` | The list of named sizes |
| `datum/viewer.py` | The 3D view: OpenCascade drawing inside a Qt window |
| `datum/app.py` | The main window |
| `datum/selftest.py` | Checks the real window with a fake mouse |
| `packaging/` | Turns it into a program that doesn't need Python, and the Windows installer |
| `.github/workflows/windows.yml` | Builds, installs and checks the Windows version when I push a `v…` tag |
| `examples/` | Designs to open and change |

The Windows build leaves its results and screenshots on the `build-report` branch.

## Licence

Datum is under the [MIT licence](LICENSE). It's built with [Open CASCADE](https://github.com/Open-Cascade-SAS/OCCT), [build123d](https://github.com/gumyr/build123d), [Qt](https://www.qt.io) and [planegcs](https://github.com/spookylukey/planegcs) (FreeCAD's sketch solver), which have their own licences. The installer includes all of them in `THIRD-PARTY-LICENSES.txt`.
