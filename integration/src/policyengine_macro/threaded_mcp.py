"""A FastMCP server that keeps answering while a model runs.

The MCP SDK calls a synchronous tool directly on the event loop. Every tool
here is synchronous, so one model run used to stop the whole process from
reading any other request. ``ThreadedFastMCP`` runs each tool in a worker
thread instead. The tool functions themselves stay ordinary functions: the CLI
and direct Python calls are unchanged.

Models still run one at a time. Their caches in ``core`` and the first import
of policyengine are not safe to use from two threads, so every tool takes
``_MODEL_LOCK`` unless it is named in ``LOCK_FREE_TOOLS``. A new tool is
therefore locked until somebody has checked it.
"""

from __future__ import annotations

import functools
import inspect
import sys
import threading
from collections.abc import Callable
from typing import Any

import anyio
import anyio.to_thread
from mcp.server.fastmcp import FastMCP

# Tools that run no model, each read for shared state on 24 Dec 2026.
LOCK_FREE_TOOLS = frozenset({
    # Hand work to Modal, or wait for it. Modal's blocking calls may be made
    # from any thread, and the backend is set once, before the first request.
    "start_job",
    "get_job_result",
    # Pure functions of their arguments and of constant tables; those that
    # return a table return a copy.
    "list_model_capabilities",
    "get_model_status",
    "recommend_model",
    "format_score_report",
    "list_reform_variables",
    "frbus_list_variables",
    "hank_summary",
    # Read committed files and keep no cache. See _FIRST_IMPORT.
    "model_summary",
    "frbus_summary",
    # Read the cached DEFINE-UK run through functools.lru_cache, which is
    # thread-safe. The hosted server has no define_uk and returns
    # instructions. Locally the first call imports define_uk without the lock.
    "define_list_scenarios",
    "define_scenario",
})
# Not in the list on purpose: list_reform_parameters. It imports policyengine
# and reads the live parameter tree, which a model run in another thread may be
# building at that moment.

# These two import a model package. Two threads importing packages that import
# each other can see one half-loaded, so they take the lock until the package
# is loaded. The hosted server loads both before it takes requests.
_FIRST_IMPORT = {"model_summary": "boe_var.data", "frbus_summary": "frbus"}

# Taken and released inside the worker thread, by the call that runs the model.
# A cancelled request can therefore neither release it early nor keep it.
# Not reentrant: a tool must call core functions, never another registered tool.
_MODEL_LOCK = threading.Lock()

# Model calls wait their turn here, on the event loop, so a waiting call uses
# no thread, and one that is cancelled while waiting never runs. This is only
# the queue. It is not enough on its own: if the asyncio task is cancelled
# directly, anyio gives the place back while the thread is still running.
_MODEL_QUEUE = anyio.CapacityLimiter(1)

# Other tools use anyio's default limit of 40 threads. The hosted server takes
# at most 20 requests per container (max_inputs), each request is one tool
# call, and only one model call holds a thread at a time. A request that was
# dropped can leave a thread behind for at most get_job_result's 60 seconds.
# If the limit were ever reached, calls would wait and not fail.


def _is_loaded(module: str) -> bool:
    """True once ``module`` is imported completely, not only started."""
    found = sys.modules.get(module)
    return found is not None and not getattr(found.__spec__, "_initializing", False)


def needs_model_lock(tool: str) -> bool:
    if tool not in LOCK_FREE_TOOLS:
        return True
    module = _FIRST_IMPORT.get(tool)
    return module is not None and not _is_loaded(module)


def _run_locked(call: Callable[[], Any]) -> Any:
    with _MODEL_LOCK:
        return call()


def in_worker_thread(fn: Callable[..., Any], tool: str) -> Callable[..., Any]:
    """``fn`` as a coroutine function with the same signature and docstring."""

    @functools.wraps(fn)
    async def run(*args: Any, **kwargs: Any) -> Any:
        call = functools.partial(fn, *args, **kwargs)
        if needs_model_lock(tool):
            return await anyio.to_thread.run_sync(
                _run_locked, call, limiter=_MODEL_QUEUE
            )
        return await anyio.to_thread.run_sync(call)

    return run


class ThreadedFastMCP(FastMCP):
    """FastMCP whose synchronous tools run in worker threads."""

    def add_tool(self, fn: Callable[..., Any], name: str | None = None, **options: Any) -> None:
        if not inspect.iscoroutinefunction(fn):
            fn = in_worker_thread(fn, name or fn.__name__)
        super().add_tool(fn, name=name, **options)
