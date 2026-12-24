"""Run the hosted server's models in a process of their own.

The MCP SDK calls a synchronous tool on the event loop, so one model run stops
the server reading any other request, and Modal answers 408 to a request it
cannot read within 5 seconds. A thread is not enough: importing a model's
compiled libraries can hold Python's global lock, and that stops the event
loop from any thread. A second process shares neither the lock nor a crash.

Only ``modal_app.serve`` calls ``run_models_in_own_process``. The local stdio
server, the CLI and direct Python calls are unchanged.
"""

from __future__ import annotations

import asyncio
import functools
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Any

import anyio.to_thread

# They wait for Modal, for up to a minute, and run no model. They need the job
# backend, which exists only in the server's process, so they get a thread.
WAITING_TOOLS = frozenset({"start_job", "get_job_result"})

# Constant tables and arithmetic on the arguments: milliseconds, on the event
# loop as before. Every tool not named here or above goes to the model process.
INSTANT_TOOLS = frozenset({
    "list_model_capabilities",
    "get_model_status",
    "recommend_model",
    "format_score_report",
    "list_reform_variables",
    "hank_summary",
})


def _load() -> None:
    """Get the model process ready before the first call: import the tools and
    parse the SVAR's committed results (no estimation)."""
    from policyengine_macro import core, mcp_server  # noqa: F401

    core.svar_summary()


def _call(tool: str, arguments: dict[str, Any]) -> Any:
    """Runs in the model process."""
    from policyengine_macro.mcp_server import mcp

    try:
        return mcp._tool_manager.get_tool(tool).fn(**arguments)
    except Exception as e:
        # Same text for the caller. Some exceptions cannot be sent between
        # processes, and failing to read one would look like a crash.
        raise RuntimeError(str(e)) from None


class ModelProcess:
    """One process, so one model at a time and one set of model caches."""

    def __init__(self) -> None:
        self._start()

    def _start(self) -> None:
        self._pool = ProcessPoolExecutor(
            max_workers=1, mp_context=multiprocessing.get_context("spawn")
        )
        self._pool.submit(_load)

    async def call(self, tool: str, arguments: dict[str, Any]) -> Any:
        pool = self._pool
        try:
            return await asyncio.wrap_future(pool.submit(_call, tool, arguments))
        except BrokenProcessPool:
            # Calls that were waiting fail too. The first to get here replaces
            # the process. None is repeated: it may be what stopped it.
            if self._pool is pool:
                self._start()
            raise RuntimeError(
                "the model process stopped before this call finished; it has "
                "been restarted, so please try again"
            ) from None


def run_models_in_own_process(mcp) -> ModelProcess:
    """Send ``mcp``'s model tools to one other process, from now on."""
    models = ModelProcess()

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
