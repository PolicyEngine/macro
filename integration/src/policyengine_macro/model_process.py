"""Run the hosted server's models in a process of their own.

The MCP SDK calls a synchronous tool on the event loop, so one model run stops
the server reading any other request, and Modal answers 408 to a request it
cannot read within 5 seconds. A thread is not enough: loading a model's
compiled libraries can hold Python's global lock, and that stops the event
loop from any thread. A second process shares neither the lock nor a crash.

The process is spawned, never forked, and the web process imports no model.
It stays up, so the model caches in ``core`` live there and warm calls stay
fast. It runs one call at a time. ``ProcessPoolExecutor`` gives every call its
own future, so a reply cannot reach another caller.

Only ``modal_app.serve`` calls ``run_models_in_own_process``. The local stdio
server, the CLI and direct Python calls are unchanged.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import multiprocessing
import os
import signal
import time
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Any

import anyio.to_thread

log = logging.getLogger(__name__)

# The longest one call may run, not counting its wait. The same as the serve
# function's ``timeout`` in modal_app.py, which cannot see a call stuck in here.
CALL_LIMIT_SECONDS = 600

# They wait for Modal, for up to a minute, and run no model. They need the job
# backend, which exists only in the web process, so they get a thread there.
WAITING_TOOLS = frozenset({"start_job", "get_job_result"})

# Constant tables and arithmetic on the arguments: milliseconds, on the event
# loop as before. They import no model (tested). Every tool not named here or
# above goes to the model process.
INSTANT_TOOLS = frozenset({
    "list_model_capabilities",
    "get_model_status",
    "recommend_model",
    "format_score_report",
    "list_reform_variables",
    "hank_summary",
})


def _load() -> int:
    """Runs first in the model process, so that the first call need not wait
    for the imports. Returns the process id."""
    from policyengine_macro import core, mcp_server  # noqa: F401

    try:
        core.svar_summary()  # parses committed results; no estimation
    except Exception:
        pass
    return os.getpid()


def _call(
    tool: str, arguments: dict[str, Any], limit: int
) -> tuple[Any, str | None, str, float]:
    """Runs in the model process: (result, error text, outcome, seconds).

    An error comes back as its text, which is all the caller is shown. Some
    exceptions cannot be sent between processes.

    A call that runs past ``limit`` seconds ends the whole process, which is
    then replaced. The default action of SIGALRM does that even while native
    code is running, where a Python handler would have to wait.
    """
    from policyengine_macro.mcp_server import mcp

    began = time.monotonic()
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(limit)
    try:
        result, error, outcome = mcp._tool_manager.get_tool(tool).fn(**arguments), None, "ok"
    except BaseException as e:
        result, error, outcome = None, str(e), type(e).__name__
    finally:
        signal.alarm(0)
    return result, error, outcome, time.monotonic() - began


def _log_call(tool: str, asked: float, done: Future) -> None:
    """One line per call, also when the caller has gone. Never the arguments."""
    total = time.monotonic() - asked
    if done.cancelled():
        log.info("%s: dropped by its caller after %.1fs, before it ran", tool, total)
    elif (error := done.exception()) is not None:
        log.warning("%s: %s after %.1fs", tool, type(error).__name__, total)
    else:
        _, _, outcome, ran = done.result()
        log.info("%s: %s, ran %.1fs, waited %.1fs", tool, outcome, ran, total - ran)


class ModelProcess:
    """The process, and its replacement if it stops."""

    def __init__(self, limit: int = CALL_LIMIT_SECONDS) -> None:
        self._limit = limit
        self._start()

    def _start(self) -> None:
        self._pool = ProcessPoolExecutor(
            max_workers=1, mp_context=multiprocessing.get_context("spawn")
        )
        began = time.monotonic()
        self._ready = self._pool.submit(_load)
        # Kept for its exit code: the pool forgets the process when it stops.
        self._process = next(iter(self._pool._processes.values()))
        log.info("model process %s starting", self._process.pid)

        def report(ready: Future) -> None:
            if not ready.cancelled() and ready.exception() is None:
                log.info("model process %s ready after %.1fs",
                         ready.result(), time.monotonic() - began)

        self._ready.add_done_callback(report)

    async def _replace(self, stopped: ProcessPoolExecutor) -> None:
        """Start a new process, once however many calls ask, and wait for it."""
        try:
            if self._pool is stopped:
                process = self._process
                self._start()
                # The pool's thread collects the exit code, a moment later.
                for _ in range(20):
                    if process.exitcode is not None:
                        break
                    await asyncio.sleep(0.05)
                log.error("model process %s stopped, exit code %s",
                          process.pid, process.exitcode)
            await asyncio.shield(asyncio.wrap_future(self._ready))
        except Exception as e:
            log.error("model process could not be restarted: %s", type(e).__name__)
            raise RuntimeError(
                "the model process stopped and could not be restarted, so no "
                "model can run on this server at the moment"
            ) from None

    async def call(self, tool: str, arguments: dict[str, Any]) -> Any:
        asked = time.monotonic()
        try:
            future = self._pool.submit(_call, tool, arguments, self._limit)
        except BrokenProcessPool:
            # It stopped while idle. This call was never sent, so send it now.
            await self._replace(self._pool)
            future = self._pool.submit(_call, tool, arguments, self._limit)
        pool = self._pool
        future.add_done_callback(functools.partial(_log_call, tool, asked))
        try:
            result, error, _, _ = await asyncio.wrap_future(future)
        except BrokenProcessPool:
            # Not repeated: this call may be what stopped the process.
            await self._replace(pool)
            raise RuntimeError(
                "the model process stopped before this call finished, or a "
                f"call ran past the {self._limit}-second limit. It has been "
                "restarted, so please try again; run long calls with start_job"
            ) from None
        if error is not None:
            raise RuntimeError(error)
        return result


def run_models_in_own_process(mcp, limit: int = CALL_LIMIT_SECONDS) -> ModelProcess:
    """Send ``mcp``'s model tools to one other process, from now on."""
    models = ModelProcess(limit)

    def in_model_process(name: str):
        async def run(**arguments: Any) -> Any:
            return await models.call(name, arguments)

        return run

    def in_thread(fn):
        async def run(**arguments: Any) -> Any:
            return await anyio.to_thread.run_sync(functools.partial(fn, **arguments))

        return run

    for name, tool in mcp._tool_manager._tools.items():
        if name in INSTANT_TOOLS:
            continue
        tool.fn = in_thread(tool.fn) if name in WAITING_TOOLS else in_model_process(name)
        tool.is_async = True
    return models
