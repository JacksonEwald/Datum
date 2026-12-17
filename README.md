# Datum

A free, offline CAD program for designing 3D prints and robotics parts.

![Making a plate with four holes in Datum, then changing its size](docs/demo.gif)

Draw a shape with exact sizes, pull it into a solid, drill holes, and export it for 3D printing. Every step stays editable, so changing one size updates the whole part.

**It's early.** Datum makes plates, spacers, and simple stepped parts well today. Pockets, rounded edges, hollow shells and sketching on any face are next. A robotics toolbox with screw, bearing and motor mounts comes later.

- **Offline:** no account and no cloud. It only goes online when you click **Check for updates**.
- **Exact:** it uses Open CASCADE, the same geometry engine as FreeCAD, so a 3.4 mm hole is a true circle.
- **Yours:** designs are small readable files on your own computer.

## Install

1. Download the **setup.exe** file from the [newest release](https://github.com/JacksonEwald/Datum/releases/latest).
2. Run it. You don't need an administrator password.
3. If Windows says it protected your PC, click **More info**, then **Run anyway**. It says that because Datum isn't signed, which costs money every year.

You need 64-bit Windows 10 or 11. On Linux, run it from the code (below).

## Making a part

1. **Rectangle** or **Circle** draws a flat shape on the ground. Type its sizes on the right.
2. **Pull** turns it into a solid.
3. **Holes** drills one hole, or a pattern: 2 columns and 2 rows makes four.
4. Click any step in the list to change its sizes. The whole part updates.
5. **Export STL** saves it for the slicer. Sizes are in millimetres.

If a step can't work, Datum says which one and why, and keeps the last good part on screen.

| Do this | What happens |
|---|---|
| Left drag | Spin |
| Right or middle drag | Slide |
| Wheel | Zoom towards the mouse |
| Click a face | Pick it and show its size |
| 1, 2, 3, 4 | Home, Top, Front and Right views |
| R, C, P, H | Rectangle, Circle, Pull, Holes |
| Ctrl+Z, Ctrl+Y | Undo, redo |
| Ctrl+S, Ctrl+E | Save, export STL |

## Why I'm making it

Someone building a small robot shouldn't have to look up hole sizes and learn a huge program to make a motor bracket. Datum won't match professional CAD, and it isn't trying to. I want it to make printable mechanical parts really easy to design.

A *datum* is the reference point or surface that engineers measure everything else from.

## Stages

| Stage | What it adds | Test part | Status |
|---|---|---|---|
| 1 | Modelling tools: sketch, pull, holes, then pockets, rounded edges, shells, sketching on faces, STEP | Electronics case | **First part done** (0.1.0), the rest is next |
| 2 | Smart sketches: rules that hold a sketch together, and named sizes | L-shaped bracket | Planned |
| 3 | Robotics toolbox: screws, inserts, bearings, motors, fits | Servo mount | Planned |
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
| `datum/build.py` | Turns the steps into a solid, and writes STL files |
| `datum/geometry.py` | Measures shapes and describes picked faces |
| `datum/update.py`, `datum/updater_ui.py` | Help → Check for updates |
| `datum/panel.py` | The step list and size boxes |
| `datum/viewer.py` | The 3D view: OpenCascade drawing inside a Qt window |
| `datum/app.py` | The main window |
| `datum/selftest.py` | Checks the real window with a fake mouse |
| `packaging/` | Turns it into a program that doesn't need Python, and the Windows installer |
| `.github/workflows/windows.yml` | Builds, installs and checks the Windows version when I push a `v…` tag |

The Windows build leaves its results and screenshots on the `build-report` branch.

## Licence

Datum is under the [MIT licence](LICENSE). It's built with [Open CASCADE](https://github.com/Open-Cascade-SAS/OCCT), [build123d](https://github.com/gumyr/build123d) and [Qt](https://www.qt.io), which have their own licences. The installer includes all of them in `THIRD-PARTY-LICENSES.txt`.
