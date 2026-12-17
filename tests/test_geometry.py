from build123d import Align, Box, Cylinder

from datum.geometry import face_info


def test_each_side_is_named_and_measured():
    box = Box(60, 40, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))
    found = {i.name: i.size for i in (face_info(f.wrapped) for f in box.faces())}
    assert found == {
        "Top": (60, 40), "Bottom": (60, 40),
        "Front": (60, 20), "Back": (60, 20),
        "Left": (40, 20), "Right": (40, 20),
    }


def test_round_faces_show_their_diameter():
    names = sorted(face_info(f.wrapped).name for f in Cylinder(1.7, 10).faces())
    assert names == ["Bottom", "Round, 3.4 mm across,", "Top"]
