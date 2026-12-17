"""The geometry process: same answers, and it can crash without taking Datum with it."""

import os
from pathlib import Path

import pytest
from test_tools import TOP, block, build, edges, face, upright

from datum.engine import CRASHED, Cancelled, Engine, serve
from datum.model import Document, Hollow, Holes, Round


@pytest.fixture(scope="module")
def engine():
    engine = Engine()
    yield engine
    engine.stop()


def case():
    doc = block()
    doc.add(Round, edges=edges(doc, upright), radius=5)
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    return doc


def test_the_part_and_its_names_arrive_unchanged(engine):
    doc = case()
    there = build(doc)
    here, size = engine.build(doc.steps)
    assert here.part.volume == pytest.approx(there.part.volume, rel=1e-12)
    assert size.size == (60, 40, 20)
    assert here.places == there.places
    from build123d import Face

    def described(body):
        return sorted(
            (sorted(names), *(round(v, 6) for v in Face(shape).center()), round(Face(shape).area, 6))
            for shape, names in body.named_faces()
        )

    assert described(here.body) == described(there.body)


def test_an_unchanged_part_is_the_same_object(engine):
    doc = case()
    first, _ = engine.build(doc.steps)
    doc.add(Holes, x=500)  # fails, so the part stays
    second, _ = engine.build(doc.steps)
    assert second.part is first.part and second.failed_id == 5


def serve_and_die(pipe):
    """A geometry process that drops dead on the third step."""

    class Pipe:
        recv = staticmethod(pipe.recv)

        @staticmethod
        def send(answer):
            pipe.send(answer)
            if answer == ("step", 3):
                os._exit(1)

    serve(Pipe)


def test_when_the_process_dies_the_step_is_named_and_the_part_stays():
    class Doomed(Engine):
        serve = staticmethod(serve_and_die)

    doomed, doc = Doomed(), case()
    for _ in range(2):
        result, size = doomed.build(doc.steps)
        assert result.failed_id == 3 and result.problem == CRASHED
        assert size.volume == pytest.approx(48000)
    assert doomed.build(doc.steps[:2])[0].failed_id is None
    doomed.stop()


def test_a_real_crash_names_the_step_and_keeps_the_last_good_part(engine):
    """Rounding these edges crashes OpenCascade 8.0.1 itself, every time on Linux."""
    doc = Document.open(Path(__file__).with_name("crashes-opencascade.datum.json"))
    before, size = engine.build(doc.steps[:-1])
    assert before.failed_id is None
    for _ in range(2):  # the second time it's remembered, not crashed again
        result, again = engine.build(doc.steps)
        if result.problem != CRASHED:
            pytest.skip("OpenCascade survives this one here")
        assert result.failed_id == doc.steps[-1].id and result.problem == CRASHED
        assert again.volume == pytest.approx(size.volume)
    doc.delete(doc.steps[-1].id)
    assert engine.build(doc.steps)[0].failed_id is None


def test_a_slow_one_can_be_cancelled(engine):
    doc = block(200, 200, 5)
    doc.add(Holes, columns=20, rows=20, spacing_x=9, spacing_y=9)
    with pytest.raises(Cancelled):
        engine.build(doc.steps, cancelled=lambda: True)
    assert engine.build(doc.steps[:2])[1].size == (200, 200, 5)


def test_nothing_is_nothing(engine):
    result, size = engine.build(Document().steps)
    assert result.part is None and size is None
