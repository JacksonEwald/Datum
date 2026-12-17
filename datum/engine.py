"""Runs the geometry in its own process.

OpenCascade can crash outright on an awkward shape, and nothing in Python can
catch that. In a separate process it only takes itself down: Datum stays open,
starts another one, and says which step was to blame.
"""

import multiprocessing
import sys
import time
from dataclasses import replace

from build123d.persistence import deserialize_shape, serialize_shape

from datum.build import Builder, Result, measure, result_of, separate
from datum.naming import Body

CRASHED = "This shape was too much for the geometry engine. Try a slightly different size."
GAVE_UP = "This took too long, so Datum stopped it. Try a simpler shape or a different size."


class Cancelled(Exception):
    """Something newer is wanted, so this answer isn't needed."""


def serve(pipe) -> None:
    """The other process: build what's asked for until the pipe closes."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetErrorMode(0x0003)  # no "stopped working" box if it crashes
    builder, sent = Builder(), None
    while True:
        try:
            steps = pipe.recv()
        except (EOFError, OSError):
            return
        result = builder.build(steps, starting=lambda step: pipe.send(("step", step.id)))
        plain = (result.failed_id, result.problem, result.places)
        if sent is not None and sent[0] is result.body:
            pipe.send(("same", plain))
            continue
        shape = names = size = None
        if result.body is not None:
            shown = separate(result)
            shape, names = serialize_shape(shown.body.shape), shown.body.names
            size = measure(shown.part)
        sent = (result.body,)
        pipe.send(("new", plain, shape, names, size))


class Engine:
    """This side: hands over the steps and waits. Used from a background thread."""

    LONGEST = 120  # seconds for one step
    serve = staticmethod(serve)

    def __init__(self):
        self._process = None
        self._pipe = None
        self._last = (None, None)
        self._crashes = {}  # steps that end in a crash: what to say about it

    def start(self) -> None:
        if self._process is None:
            # "spawn" starts clean. Copying this process would copy its window too.
            context = multiprocessing.get_context("spawn")
            self._pipe, theirs = context.Pipe()
            self._process = context.Process(target=self.serve, args=(theirs,), daemon=True)
            self._process.start()
            theirs.close()
            self._last = (None, None)

    def stop(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.join(5)
            self._pipe.close()
            self._process = self._pipe = None

    def build(self, steps, cancelled=lambda: False):
        """Returns the result and its measurements."""
        steps = tuple(steps)
        for count in range(1, len(steps) + 1):
            if steps[:count] in self._crashes:
                return self._without(steps, count - 1, self._crashes[steps[:count]], cancelled)
        if not steps:
            return Result(None), None
        self.start()
        step_id, problem = None, CRASHED
        try:
            self._pipe.send(steps)
            since = time.monotonic()
            while True:
                if self._pipe.poll(0.05):
                    answer = self._pipe.recv()
                    if answer[0] != "step":
                        return self._read(answer)
                    step_id, since = answer[1], time.monotonic()
                elif cancelled():
                    self.stop()
                    raise Cancelled
                elif step_id is not None and time.monotonic() - since > self.LONGEST:
                    problem = GAVE_UP
                    break
        except (EOFError, OSError):
            pass
        self.stop()
        if step_id is None:
            raise RuntimeError("the geometry engine didn't start")
        good = next(n for n, step in enumerate(steps) if step.id == step_id)
        self._crashes[steps[: good + 1]] = problem
        return self._without(steps, good, problem, cancelled)

    def _without(self, steps, good, problem, cancelled):
        """The part as it was before the step that crashed."""
        result, size = self.build(steps[:good], cancelled)
        if result.failed_id is None:
            result = replace(result, failed_id=steps[good].id, problem=problem)
        return result, size

    def _read(self, answer):
        kind, (failed_id, problem, places), *rest = answer
        if kind == "new":
            shape, names, size = rest
            body = None
            if shape is not None:
                body = Body(deserialize_shape(shape))
                body.names = names
            self._last = (result_of(body), size)
        shown, size = self._last
        # The same solid as last time stays the same object, so the 3D view doesn't
        # draw it again and a picked face stays picked.
        return replace(shown, failed_id=failed_id, problem=problem, places=places), size
