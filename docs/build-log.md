# Build log

How Datum is going, one entry per build, newest first: what works now, what went wrong, and what's next. The [plan](plan.md) has the whole road ahead.

To hear about new versions, click **Watch → Custom → Releases** at the top of the [repo](https://github.com/JacksonEwald/Datum).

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
