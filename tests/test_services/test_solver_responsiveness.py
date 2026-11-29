"""The native solver must leave the API loop responsive and cap concurrency."""

import asyncio
import threading

import pytest

from src.services.verified_decision import _run_solver


@pytest.mark.asyncio
async def test_solver_does_not_block_the_event_loop():
    started = threading.Event()
    release = threading.Event()

    def solve():
        started.set()
        if not release.wait(2):
            raise TimeoutError("The event loop did not release the solver")
        return "verified"

    task = asyncio.create_task(_run_solver(solve))
    try:
        while not started.is_set() and not task.done():
            await asyncio.sleep(0.001)
        assert started.is_set()
        # The coroutine can only reach this point while the solve is blocked
        # if its work was correctly moved outside the event loop.
        assert not task.done()
    finally:
        release.set()
    assert await task == "verified"


@pytest.mark.asyncio
async def test_solver_admission_caps_concurrency():
    release = threading.Event()
    two_started = threading.Event()
    lock = threading.Lock()
    running = 0
    peak = 0

    def solve():
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
            if running == 2:
                two_started.set()
        try:
            if not release.wait(2):
                raise TimeoutError("The event loop did not release the solvers")
        finally:
            with lock:
                running -= 1

    tasks = [asyncio.create_task(_run_solver(solve)) for _ in range(4)]
    try:
        while not two_started.is_set() and not any(task.done() for task in tasks):
            await asyncio.sleep(0.001)
        assert two_started.is_set()
        await asyncio.sleep(0.01)
        assert peak == 2
    finally:
        release.set()
        await asyncio.gather(*tasks)
    assert peak == 2
