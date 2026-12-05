"""A calculation running in a worker thread, which can be cancelled.

Cancellation has two stages:

1. **cooperative:** the calculation calls ``check`` (through its progress callback) between
   steps and stops there;
2. **forced:** some library calls take tens of seconds without returning control. If the
   thread is still running after ``grace`` seconds, ``CalculationCancelled`` is raised
   inside it with CPython's ``PyThreadState_SetAsyncExc``, at the next Python instruction.

Whatever a cancelled calculation produced is discarded.
"""

from __future__ import annotations

import contextlib
import ctypes
import threading
from collections.abc import Callable
from typing import Any

#: Seconds given to the cooperative stop before forcing it.
GRACE = 1.0
_RETRY = 0.5  # s, between forced attempts (a library may swallow the exception)


class CalculationCancelled(BaseException):
    """The user cancelled the calculation.

    Derives from ``BaseException`` so that ``except Exception`` blocks along the way do not
    swallow it.
    """


def _raise_in(ident: int, exception: type[BaseException] | None) -> None:
    target = None if exception is None else ctypes.py_object(exception)
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(ident), target)


class Job:
    """Runs ``work(job)`` in a thread and then calls ``done(job, value, error)`` there."""

    def __init__(
        self,
        work: Callable[[Job], Any],
        done: Callable[[Job, Any, Exception | None], None],
        grace: float = GRACE,
    ):
        self._work = work
        self._done = done
        self._grace = grace
        self._cancel = threading.Event()
        self._finished = threading.Event()
        self._lock = threading.RLock()
        self._interruptible = False
        self._thread = threading.Thread(target=self._run, name="calphad-job", daemon=True)

    def start(self) -> Job:
        self._thread.start()
        return self

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    @property
    def running(self) -> bool:
        return not self._finished.is_set()

    def check(self) -> None:
        """Stops here if the user asked to cancel."""
        if self._cancel.is_set():
            raise CalculationCancelled

    @contextlib.contextmanager
    def shielded(self):
        """Section that must not be interrupted by a forced cancellation."""
        with self._lock:
            yield

    def cancel(self) -> None:
        if self._cancel.is_set() or not self.running:
            return
        self._cancel.set()
        threading.Thread(target=self._force, name="calphad-cancel", daemon=True).start()

    def wait(self, timeout: float | None = None) -> bool:
        """Blocks until the job is over; returns ``False`` on timeout."""
        return self._finished.wait(timeout)

    def _force(self) -> None:
        delay = self._grace
        while not self._finished.wait(delay):
            with self._lock:
                if self._interruptible:
                    _raise_in(self._thread.ident, CalculationCancelled)
            delay = _RETRY

    def _seal(self) -> None:
        """From here on no forced cancellation may arrive."""
        while True:
            try:
                with self._lock:
                    self._interruptible = False
                    _raise_in(threading.get_ident(), None)  # drops a pending one
                return
            except CalculationCancelled:
                continue

    def _run(self) -> None:
        value, error = None, None
        try:
            try:
                self._interruptible = True
                self.check()
                value = self._work(self)
            finally:
                self._seal()
        except CalculationCancelled:
            pass
        except Exception as caught:  # noqa: BLE001 - handed over to ``done``
            error = caught
        try:
            if self.cancelled:
                value, error = None, None
            self._done(self, value, error)
        finally:
            self._finished.set()
