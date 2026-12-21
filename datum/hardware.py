"""Sizes of real screws, nuts and inserts, so holes fit the parts that go in them.

All in mm. The screw holes are the ISO 273 clearance holes. The rest are the
common hobby parts: check them against your own, because makers differ.
"""

SCREWS = ("M2", "M2.5", "M3", "M4", "M5")
FITS = ("close", "normal", "loose")

# ISO 273 clearance holes: close, normal, loose.
CLEARANCE = {
    "M2": (2.2, 2.4, 2.6),
    "M2.5": (2.7, 2.9, 3.1),
    "M3": (3.2, 3.4, 3.6),
    "M4": (4.3, 4.5, 4.8),
    "M5": (5.3, 5.5, 5.8),
}

# The widest flat (countersunk) head, so any common one sits flush or just below:
# ISO 14581 for M2 and M2.5, ISO 10642 (hex socket) for M3 to M5. Both have 90° heads.
HEAD = {"M2": 3.8, "M2.5": 4.7, "M3": 6.72, "M4": 8.96, "M5": 11.2}
HEAD_ROOM = 0.4  # added to the head, so it doesn't stand proud

# Hex nuts (ISO 4032): across the flats, and thickness.
NUT = {
    "M2": (4.0, 1.6),
    "M2.5": (5.0, 2.0),
    "M3": (5.5, 2.4),
    "M4": (7.0, 3.2),
    "M5": (8.0, 4.7),
}
NUT_ROOM = 0.2  # across the flats, so the nut slides in
NUT_DEPTH_ROOM = 0.3  # so the nut sits just below the face

# Heat-set inserts, the common short kind: hole size, and insert length.
INSERT = {
    "M2": (3.2, 4.0),
    "M2.5": (3.6, 5.7),
    "M3": (4.0, 5.7),
    "M4": (5.6, 8.1),
    "M5": (6.4, 9.5),
}
INSERT_ROOM = 1.0  # deeper than the insert, for the plastic it pushes down

CORRECTION = (-1.0, 1.0)  # the most a printer correction can be, either way


def clearance(screw, fit) -> float:
    return CLEARANCE[screw][FITS.index(fit)]


def insert_depth(screw) -> float:
    """How deep to make a hole for an insert."""
    return INSERT[screw][1] + INSERT_ROOM
