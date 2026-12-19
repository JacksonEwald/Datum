"""Names, switching steps off, changing their order, and saying what's missing."""

import json

import pytest
from test_tools import FRONT, TOP, block, build, edges, face, upright, volume

from datum.model import (
    Circle,
    DesignError,
    Document,
    FaceRef,
    Hollow,
    Holes,
    Mirror,
    Pocket,
    Pull,
    Repeat,
    Round,
    left_out,
    usable,
)


def case():
    """1, 2: block. 3: round corners. 4: hollow. 5, 6: a post inside. 7: an opening. 8: cut it."""
    doc = block()
    doc.add(Round, edges=edges(doc, upright), radius=5)
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    floor = face(doc, TOP, 1)
    doc.add(Circle, diameter=6, on=floor)
    doc.add(Pull, sketch=5, height=8)
    doc.add(Circle, diameter=4, y=12, on=face(doc, FRONT))
    doc.add(Pocket, sketch=7, reach="wall")
    return doc


def kinds(doc):
    return [s.kind for s in doc.steps]


# --- names -------------------------------------------------------------------


def test_a_name_is_tidied_saved_and_can_be_cleared(tmp_path):
    doc = block()
    doc.rename(2, "  Main \n body  ")
    assert doc.step(2).called == "Main body"
    doc.save(tmp_path / "a.datum.json")
    assert Document.open(tmp_path / "a.datum.json").steps == doc.steps
    doc.rename(2, "x" * 500)
    assert len(doc.step(2).name) == 60
    doc.rename(2, "   ")
    assert doc.step(2).called == "Pull"
    doc.undo()
    doc.undo()
    assert doc.step(2).called == "Main body"


def test_a_name_does_not_rebuild_the_part():
    doc = block()
    before = usable(doc.steps)
    doc.rename(1, "Outside")
    assert usable(doc.steps) == before


# --- switching off -------------------------------------------------------------


def test_off_and_on_gives_the_same_part_back():
    doc = case()
    full, steps = volume(doc), doc.steps
    doc.change(6, off=True)
    assert volume(doc) < full
    doc.change(6, off=False)
    assert doc.steps == steps and volume(doc) == pytest.approx(full)


def test_steps_that_need_it_are_left_out_and_the_rest_still_works():
    doc = case()
    doc.change(4, off=True)  # the hollow: the post stood on its floor
    assert left_out(doc.steps) == {4: frozenset(), 5: {4}, 6: {4}}
    result = build(doc)
    assert len(result.part.solids()) == 1 and {7, 1} <= result.places.keys()
    assert doc.explain_left_out() == [
        "Hollow (step 4) is switched off. Steps 5 and 6 need it, so they are left out too."
    ]
    assert not doc.left_out_for_good()


def test_a_round_that_is_off_does_not_take_the_hollow_with_it():
    doc = case()
    doc.change(3, off=True)
    assert left_out(doc.steps).keys() == {3}
    build(doc)


def test_a_sketch_that_is_off_is_not_waiting_to_be_pulled():
    doc = block()
    doc.add(Circle)
    assert [s.id for s in doc.waiting_sketches()] == [3]
    doc.change(3, off=True)
    assert doc.waiting_sketches() == []


def test_copies_need_the_step_they_copy_but_a_mirrored_part_does_not():
    doc = block()
    doc.add(Holes, x=-20)
    doc.add(Repeat, target=3)
    doc.add(Mirror, target=3, what="part", at=40)
    doc.change(3, off=True)
    assert left_out(doc.steps) == {3: frozenset(), 4: {3}}
    build(doc)


def test_everything_off_is_an_empty_design():
    doc = block()
    doc.change(1, off=True)
    result = build(doc)
    assert result.part is None


def test_off_is_saved_and_older_files_have_everything_on(tmp_path):
    doc = case()
    doc.change(4, off=True)
    path = tmp_path / "a.datum.json"
    doc.save(path)
    assert Document.open(path).steps == doc.steps
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = 3
    for step in data["steps"]:
        del step["name"], step["off"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert all(not s.off and not s.name for s in Document.open(path).steps)


@pytest.mark.parametrize("change", [
    {"name": None}, {"name": "x" * 61}, {"name": "two\nlines"}, {"name": "\ud800"},
    {"name": 5}, {"off": 1}, {"off": None},
])
def test_damaged_names_and_switches_are_refused(tmp_path, change):
    path = tmp_path / "a.datum.json"
    block().save(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["steps"][0] |= change
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(DesignError):
        Document.open(path)


# --- a deleted step -------------------------------------------------------------


def test_a_deleted_step_is_named_and_the_rest_still_works():
    doc = case()
    doc.rename(4, "Inside")
    doc.delete(4)
    assert left_out(doc.steps) == {5: {4}, 6: {4}}
    build(doc)
    assert doc.explain_left_out() == [
        "Steps 4 and 5 need Inside, which was deleted. "
        "Click step 4 and pick something new for it, or delete it."
    ]
    assert doc.left_out_for_good()
    doc.undo()
    assert not left_out(doc.steps)


def test_the_name_is_unknown_after_opening_the_file_again(tmp_path):
    doc = case()
    doc.delete(4)
    doc.save(tmp_path / "a.datum.json")
    again = Document.open(tmp_path / "a.datum.json")
    assert again.explain_left_out()[0].startswith("Steps 4 and 5 need a step, which was deleted.")


# --- order ------------------------------------------------------------------------


def test_moving_a_step_that_nothing_minds():
    doc = case()
    full, steps = volume(doc), doc.steps
    doc.move(7, 4)  # the opening's circle, before the post
    doc.move(8, 5)
    assert [s.id for s in doc.steps] == [1, 2, 3, 4, 7, 8, 5, 6]
    assert volume(doc) == pytest.approx(full)
    doc.undo()
    doc.undo()
    assert doc.steps == steps


def test_order_changes_the_part():
    doc = block()
    doc.add(Holes, diameter=10, through=True)
    doc.add(Hollow, faces=(face(block(), TOP),), wall=2)
    first = volume(doc)
    doc.move(4, 2)  # hollow, then drill: the hole has no wall around it any more
    assert volume(doc) != pytest.approx(first)


@pytest.mark.parametrize("step_id, place, words", [
    (2, 0, "Pull (step 2) can't go above Rectangle (step 1), because it needs it."),
    (1, 1, "Rectangle (step 1) can't go below Pull (step 2), because that step needs it."),
    (5, 2, "Circle (step 5) can't go above Hollow (step 4), because it needs it."),
    (4, 7, "Hollow (step 4) can't go below Circle (step 5), because that step needs it."),
])
def test_a_step_cannot_pass_what_it_needs(step_id, place, words):
    doc = case()
    before = doc.steps
    with pytest.raises(DesignError) as error:
        doc.move(step_id, place)
    assert str(error.value) == words
    assert doc.steps == before


def test_a_face_made_by_two_steps_in_order_keeps_that_order():
    doc = block()
    doc.add(Round, edges=edges(doc, upright), radius=5)
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    names = next(
        names for names in build(doc).body.names
        if any(name.startswith("4.in(3.round") for name in names)
    )
    doc.steps += (Hollow(9, faces=(FaceRef(tuple(names)),)),)  # only its face matters here
    with pytest.raises(DesignError, match="uses a face that would be lost"):
        doc.move(4, 2)


def test_random_changes_never_break_the_list():
    """Whatever is moved, switched or deleted, the part builds or says why, and undo works."""
    import random

    chance = random.Random(4)
    doc = case()
    start = doc.steps
    for _ in range(60):
        step = chance.choice(doc.steps)
        what = chance.random()
        try:
            if what < 0.5:
                doc.move(step.id, chance.randrange(len(doc.steps)))
            elif what < 0.9:
                doc.change(step.id, off=not step.off)
            else:
                doc.delete(step.id)
        except DesignError:
            continue
        doc.explain_left_out()
        place = {s.id: n for n, s in enumerate(doc.steps)}
        assert all(place.get(s.works_on(), -1) < place[s.id] for s in doc.steps)
        if len(doc.steps) < 5:
            while doc.steps != start:
                doc.undo()
    result_of_it = kinds(doc)
    while doc.can_undo:
        doc.undo()
    while doc.can_redo:
        doc.redo()
    assert kinds(doc) == result_of_it
