"""The hosted server keeps answering while a model runs in its own process.

Local: no Modal. ``time.sleep`` in the model process stands in for a long run;
one slow test solves a real model.
"""

import ast
import asyncio
import ctypes
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from policyengine_macro import jobs, mcp_server, model_process
from policyengine_macro.model_process import (
    CALL_LIMIT_SECONDS, INSTANT_TOOLS, WAITING_TOOLS, run_models_in_own_process,
)
from tool_surface import GOLDEN_TOOLS

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def where() -> dict:
    return {"pid": os.getpid(),
            "main_thread": threading.current_thread() is threading.main_thread()}


def sleeps() -> dict:
    time.sleep(60)


def fails() -> dict:
    raise ValueError("a made-up failure")


def ignores_exceptions() -> dict:
    while True:
        try:
            time.sleep(60)
        except BaseException:
            pass


def blocks_in_native_code() -> dict:
    ctypes.PyDLL(None).sleep(60)  # PyDLL keeps Python's global lock


STAND_INS = (where, sleeps, fails, ignores_exceptions, blocks_in_native_code)


def add_stand_ins():
    """Register the tools above, in this process and in the model process."""
    for fn in STAND_INS:
        mcp_server.mcp.add_tool(fn)


@pytest.fixture
def limit():
    return CALL_LIMIT_SECONDS


@pytest.fixture
def models(limit):
    """The real server, changed as ``modal_app.serve`` does, then restored."""
    tools = mcp_server.mcp._tool_manager._tools
    before = {name: (tool.fn, tool.is_async) for name, tool in tools.items()}
    add_stand_ins()
    models = run_models_in_own_process(mcp_server.mcp, limit)
    yield models
    models._pool.shutdown(cancel_futures=True)
    for fn in STAND_INS:
        del tools[fn.__name__]
    for name, (fn, is_async) in before.items():
        tools[name].fn, tools[name].is_async = fn, is_async


async def call(tool, **arguments):
    return await mcp_server.mcp._tool_manager.call_tool(tool, arguments)


def test_every_tool_named_here_exists():
    assert INSTANT_TOOLS | WAITING_TOOLS <= set(GOLDEN_TOOLS)
    assert not INSTANT_TOOLS & WAITING_TOOLS


async def test_model_tools_run_in_another_process_with_the_same_result(models):
    assert await call("frbus_list_variables") == mcp_server.frbus_list_variables()
    # The tool itself says where it runs.
    await asyncio.wrap_future(models._pool.submit(add_stand_ins))
    there = await call("where")
    assert there == {"pid": models._process.pid, "main_thread": True}
    assert there["pid"] != os.getpid()


async def test_the_server_answers_while_a_model_runs(models, monkeypatch):
    monkeypatch.setattr(jobs, "_spawn", lambda tool, arguments: "job")
    monkeypatch.setattr(jobs, "_poll", lambda job, wait: (time.sleep(1), (False, None))[1])
    await call("frbus_list_variables")  # the process is up
    running = models._pool.submit(time.sleep, 3)
    waiting = asyncio.create_task(call("frbus_list_variables"))

    began = time.monotonic()
    poll = asyncio.create_task(call("get_job_result", job_id="job"))
    await asyncio.sleep(0.1)
    assert await call("list_model_capabilities")
    assert time.monotonic() - began < 0.8, "a waiting poll held the event loop"
    assert (await poll)["status"] == "running"

    assert not running.done() and not waiting.done()
    assert await waiting
    assert running.done(), "two calls ran at once in the model process"


async def test_an_error_reads_the_same(models):
    arguments = {"var": "NOT_A_VARIABLE", "shock": 1.0}
    with pytest.raises(Exception) as direct:
        mcp_server.frbus_shock(**arguments)
    with pytest.raises(Exception) as hosted:
        await call("frbus_shock", **arguments)
    assert str(hosted.value) == f"Error executing tool frbus_shock: {direct.value}"


def test_the_hosted_server_uses_it():
    text = (Path(__file__).parents[1] / "modal_app.py").read_text()
    assert "\n    run_models_in_own_process(mcp)\n" in text


def test_the_web_process_imports_no_model():
    code = """
import sys
from policyengine_macro import mcp_server as s
from policyengine_macro.model_process import INSTANT_TOOLS
s.list_model_capabilities(); s.get_model_status("us-hank"); s.hank_summary()
s.recommend_model("economic_shock"); s.list_reform_variables()
try: s.format_score_report({})
except Exception: pass
assert len(INSTANT_TOOLS) == 6, "call the new instant tool here"
print([m for m in ("numba", "llvmlite", "policyengine", "policyengine_uk", "policyengine_us",
    "obr_macro", "boe_var", "frbus", "sequence_jacobian", "us_hank") if m in sys.modules])
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.stdout.strip() == "[]", out.stdout + out.stderr


async def test_killed_mid_call_then_the_next_call_works(models, caplog):
    caplog.set_level(logging.INFO, model_process.__name__)
    first = await asyncio.wrap_future(models._ready)
    models._pool.submit(time.sleep, 30)
    failing = [asyncio.create_task(call("frbus_list_variables")) for _ in range(2)]
    await asyncio.sleep(0.5)
    os.kill(first, signal.SIGKILL)
    assert await call("list_model_capabilities")
    for task in failing:
        with pytest.raises(Exception, match="run long calls with start_job"):
            await task
    assert await call("frbus_list_variables") == mcp_server.frbus_list_variables()
    assert models._process.pid != first
    assert f"model process {first} stopped, exit code -9" in caplog.text
    assert caplog.text.count("starting") == 1, "it was replaced more than once"


@pytest.mark.parametrize("limit", [1])
@pytest.mark.parametrize("stuck", ["sleeps", "ignores_exceptions", "blocks_in_native_code"])
async def test_a_stuck_call_is_ended_and_the_next_one_works(models, stuck, caplog):
    caplog.set_level(logging.INFO, model_process.__name__)
    await asyncio.wrap_future(models._pool.submit(add_stand_ins))
    process, began = models._process, time.monotonic()
    with pytest.raises(Exception, match="ran past the 1-second limit.*start_job"):
        await call(stuck)
    assert time.monotonic() - began < 15
    assert process.exitcode == -signal.SIGALRM
    assert f"model process {process.pid} stopped, exit code -14" in caplog.text
    assert await call("frbus_list_variables") == mcp_server.frbus_list_variables()


@pytest.mark.parametrize("limit", [1])
async def test_the_limit_counts_neither_idle_time_nor_waiting(models):
    await asyncio.wrap_future(models._pool.submit(add_stand_ins))
    await call("frbus_list_variables")
    process = models._process
    await asyncio.sleep(1.5)
    models._pool.submit(time.sleep, 1.5)  # not a tool call, so it has no limit
    await call("frbus_list_variables")  # waits for longer than the limit
    # Not a real model: loading one can take longer than the limit.
    with pytest.raises(Exception, match="a made-up failure"):
        await call("fails")
    await asyncio.sleep(1.5)
    assert await call("frbus_list_variables")
    assert models._process is process and process.is_alive()


def test_the_limit_is_the_serve_timeout():
    tree = ast.parse((Path(__file__).parents[1] / "modal_app.py").read_text())
    serve = next(n for n in tree.body if getattr(n, "name", None) == "serve")
    timeouts = [k.value.value for d in serve.decorator_list if isinstance(d, ast.Call)
                for k in d.keywords if k.arg == "timeout"]
    assert timeouts == [CALL_LIMIT_SECONDS]


async def test_a_process_that_stopped_while_idle_is_replaced_unnoticed(models):
    os.kill(await asyncio.wrap_future(models._ready), signal.SIGKILL)
    models._process.join(5)
    await asyncio.sleep(0.5)
    assert await call("frbus_list_variables")


async def test_it_says_so_when_it_cannot_restart(models, monkeypatch):
    pid = await asyncio.wrap_future(models._ready)

    def no_process():
        raise OSError("cannot allocate memory")

    monkeypatch.setattr(models, "_start", no_process)
    models._pool.submit(time.sleep, 30)
    task = asyncio.create_task(call("frbus_list_variables"))
    await asyncio.sleep(0.5)
    os.kill(pid, signal.SIGKILL)
    with pytest.raises(Exception, match="could not be restarted"):
        await task


async def test_dropped_calls_do_not_shift_later_replies(models, monkeypatch):
    """Drop a running call and a waiting one; each later call gets its own."""
    await asyncio.wrap_future(models._ready)
    models._pool.submit(time.sleep, 1)
    dropped = [asyncio.create_task(call("frbus_list_variables")) for _ in range(3)]
    kept = [asyncio.create_task(models.call("get_model_status", {"model_id": m}))
            for m in ("obr-macro", "us-hank", "frb-us", "boe-svar")]
    await asyncio.sleep(0.2)
    for task in dropped:
        task.cancel()
    assert await asyncio.gather(*kept) == [
        mcp_server.get_model_status(m) for m in ("obr-macro", "us-hank", "frb-us", "boe-svar")]
    assert await call("frbus_list_variables") == mcp_server.frbus_list_variables()


@pytest.mark.slow
async def test_a_real_model_gives_the_same_answer(models):
    pytest.importorskip("obr_macro")
    arguments = {"var": "CGG", "shock": 1250, "periods": 4}
    hosted = await call("obr_shock", **arguments)
    direct = mcp_server.obr_shock(**arguments)
    # The time of the run is the one field that two direct calls differ in too.
    assert hosted["provenance"].pop("run_at") and direct["provenance"].pop("run_at")
    assert hosted == direct


async def test_the_log_has_times_and_no_arguments(models, caplog):
    caplog.set_level(logging.INFO, model_process.__name__)
    await call("frbus_list_variables")
    with pytest.raises(Exception):
        await call("frbus_shock", var="NOT_A_VARIABLE", shock=1.0)
    await asyncio.sleep(0.1)
    assert "frbus_list_variables: ok, ran 0.0s" in caplog.text
    assert "frbus_shock: " in caplog.text and "NOT_A_VARIABLE" not in caplog.text
