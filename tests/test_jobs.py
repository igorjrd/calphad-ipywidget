import contextlib
import threading
import time
from pathlib import Path

import pytest

from pycalphad_widgets.backends.pycalphad_backend import PycalphadBackend
from pycalphad_widgets.controller import Controller
from pycalphad_widgets.core.catalog import DatabaseCatalog
from pycalphad_widgets.jobs import CalculationCancelled, Job

DEMO = Path(__file__).parent.parent / "examples" / "demo.tdb"


def run_job(work, grace=0.1):
    outcome = {}

    def done(job, value, error):
        outcome.update(value=value, error=error, cancelled=job.cancelled)

    return Job(work, done, grace=grace).start(), outcome


def test_job_delivers_value_and_error():
    job, outcome = run_job(lambda job: 42)
    assert job.wait(5)
    assert outcome == {"value": 42, "error": None, "cancelled": False}
    job, outcome = run_job(lambda job: 1 / 0)
    assert job.wait(5)
    assert isinstance(outcome["error"], ZeroDivisionError)


def test_cooperative_cancellation():
    started = threading.Event()

    def work(job):
        started.set()
        while True:
            job.check()
            time.sleep(0.01)

    job, outcome = run_job(work, grace=60)
    assert started.wait(5)
    job.cancel()
    assert job.wait(5)
    assert outcome == {"value": None, "error": None, "cancelled": True}


def test_forced_cancellation_stops_code_that_never_checks():
    started = threading.Event()

    def work(job):
        started.set()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            with contextlib.suppress(Exception):  # a library may swallow errors
                time.sleep(0.01)
        return "finished"

    job, outcome = run_job(work)
    assert started.wait(5)
    job.cancel()
    assert job.wait(5)
    assert outcome["cancelled"] and outcome["value"] is None


def test_shielded_section_is_not_interrupted():
    inside = threading.Event()
    completed = []

    def work(job):
        with job.shielded():
            inside.set()
            for _ in range(30):
                time.sleep(0.01)
            completed.append(True)
        while True:
            time.sleep(0.01)

    job, _ = run_job(work, grace=0.05)
    assert inside.wait(5)
    job.cancel()
    assert job.wait(5)
    assert completed == [True]


class SlowBackend(PycalphadBackend):
    """Calculation that only ends when released."""

    def __init__(self):
        super().__init__()
        self.release = threading.Event()
        self.started = threading.Event()

    def run(self, handle, request, progress=None):
        self.started.set()
        while not self.release.wait(0.01):
            progress("mapping", 0.5, 1)
        return "result"


@pytest.fixture
def slow():
    backend = SlowBackend()
    controller = Controller(backend, DatabaseCatalog.from_any(DEMO), background=True)
    controller.select_database("demo.tdb")
    controller.set_elements(["FE", "CR"])
    controller.update_analysis({"composition": {"CR": "18"}})
    yield controller
    backend.release.set()


def test_background_calculation(slow):
    finished = threading.Event()
    slow.on_finished = finished.set
    slow.dispatch("run")
    job = slow.job
    assert slow.backend.started.wait(5)
    assert slow.view()["running"] and not slow.view()["cancelling"]
    slow.dispatch("run")
    assert "already running" in slow.error
    slow.backend.release.set()
    assert job.wait(5) and finished.is_set()
    assert slow.result == "result"
    assert not slow.running


def test_cancel_command(slow):
    slow.dispatch("run")
    job = slow.job
    assert slow.backend.started.wait(5)
    slow.dispatch("cancel")
    assert job.wait(5)
    view = slow.view()
    assert slow.result is None and not view["running"]
    assert view["notice"] == "Calculation cancelled."
    assert view["error"] is None
    slow.dispatch("set_elements", {"elements": ["FE", "CR"]})
    assert slow.view()["notice"] is None


def test_cancel_without_calculation(slow):
    slow.dispatch("cancel")
    assert slow.error is None


def test_synchronous_run_propagates_cancellation(slow):
    def stop(*_):
        raise CalculationCancelled

    slow.on_progress = stop
    with pytest.raises(CalculationCancelled):
        slow.run()
    assert slow.result is None
