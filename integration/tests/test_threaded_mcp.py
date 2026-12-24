"""The server must keep answering while a model runs, and run models one at a
time. Local: no Modal and no real model, only a slow stand-in for one."""

import asyncio
import json
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import uvicorn
from mcp.server.fastmcp import FastMCP

from policyengine_macro import core, jobs, mcp_server
from tool_surface import GOLDEN_TOOLS

SHOCK = {"var": "CGG", "shock": 1.0}
HANK = {"kind": "monetary", "size": -0.0025}


@pytest.fixture(scope="module")
def url():
    """The real MCP app over HTTP, served the way modal_app.serve does."""
    settings = mcp_server.mcp.settings
    before, settings.stateless_http = settings.stateless_http, True
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(
        mcp_server.mcp.streamable_http_app(), host="127.0.0.1", port=port,
        log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the test server did not start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(10)
    settings.stateless_http = before


def request(url, method, params=None, timeout=30):
    """One JSON-RPC request; returns (result, seconds)."""
    began = time.monotonic()
    reply = httpx.post(
        url, timeout=timeout,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={"Accept": "application/json, text/event-stream"})
    reply.raise_for_status()
    data = next(line[6:] for line in reply.text.splitlines() if line.startswith("data: "))
    return json.loads(data)["result"], time.monotonic() - began


def payload(reply):
    """The tool's return value, read from the text a client gets."""
    assert not reply["isError"], reply["content"]
    texts = [json.loads(part["text"]) for part in reply["content"]]
    return texts[0] if "structuredContent" not in reply else reply["structuredContent"]["result"]


def call(url, tool, arguments=None, **options):
    return request(url, "tools/call", {"name": tool, "arguments": arguments or {}}, **options)


class SlowModel:
    """Stands in for a model adapter and records when it runs."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.started = threading.Event()
        self.lock = threading.Lock()
        self.running = self.most_at_once = self.runs = 0

    def __call__(self, *args, **kwargs):
        with self.lock:
            self.running += 1
            self.runs += 1
            self.most_at_once = max(self.most_at_once, self.running)
        self.started.set()
        time.sleep(self.seconds)
        with self.lock:
            self.running -= 1
        return {"ok": True, "kwargs": sorted(kwargs)}


@pytest.fixture
def slow(monkeypatch):
    model = SlowModel(2.5)
    monkeypatch.setattr(core, "obr_shock", model)
    monkeypatch.setattr(core, "hank_shock", model)
    return model


def test_other_requests_are_answered_while_a_model_runs(url, slow):
    with ThreadPoolExecutor(1) as pool:
        model = pool.submit(call, url, "obr_shock", SHOCK)
        assert slow.started.wait(5)
        static, static_seconds = call(url, "list_reform_variables")
        listing, listing_seconds = request(url, "tools/list")
        assert not model.done(), "the model finished first, so this proves nothing"
        assert static_seconds < 1 and listing_seconds < 1
        assert not static["isError"]
        assert {t["name"] for t in listing["tools"]} == GOLDEN_TOOLS
        assert not model.result()[0]["isError"]


def test_a_waiting_poll_does_not_block_the_server_or_a_model(url, monkeypatch):
    polling = threading.Event()

    def poll(job_id, wait):
        polling.set()
        time.sleep(2.5)
        return False, None

    monkeypatch.setattr(jobs, "_spawn", lambda tool, arguments: "job")
    monkeypatch.setattr(jobs, "_poll", poll)
    monkeypatch.setattr(core, "obr_shock", SlowModel(0))
    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(call, url, "get_job_result", {"job_id": "job"})
        assert polling.wait(5)
        assert call(url, "obr_shock", SHOCK)[1] < 1
        assert not waiting.done()
        assert payload(waiting.result()[0])["status"] == "running"


def test_two_models_never_run_at_once(url, slow):
    slow.seconds = 0.3
    calls = [("obr_shock", SHOCK), ("hank_shock", HANK)] * 3
    with ThreadPoolExecutor(6) as pool:
        replies = list(pool.map(lambda c: call(url, *c)[0], calls))
    assert not any(r["isError"] for r in replies)
    assert slow.runs == 6 and slow.most_at_once == 1


def test_a_model_error_reaches_the_client_and_frees_the_lock(url, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("no such variable")

    monkeypatch.setattr(core, "obr_shock", broken)
    for _ in range(2):
        reply, _ = call(url, "obr_shock", SHOCK, timeout=5)
        assert reply["isError"]
        assert reply["content"][0]["text"] == \
            "Error executing tool obr_shock: no such variable"


@pytest.mark.parametrize("cancelled_with", ["asyncio", "anyio"])
def test_a_cancelled_run_keeps_the_lock_until_it_ends(slow, cancelled_with):
    """Both ways a request can be cancelled: the SDK's anyio scopes and a plain
    asyncio task cancel, which anyio's shield does not cover."""
    import anyio

    slow.seconds = 0.6

    async def main():
        tool = mcp_server.mcp.call_tool
        scope = anyio.CancelScope()

        async def first():
            with scope:
                await tool("obr_shock", SHOCK)

        running = asyncio.create_task(first())
        while not slow.started.is_set():
            await asyncio.sleep(0.01)
        # A call cancelled while it waits its turn must never run.
        queued = asyncio.create_task(tool("obr_shock", SHOCK))
        await asyncio.sleep(0.05)
        queued.cancel()
        scope.cancel() if cancelled_with == "anyio" else running.cancel()
        await asyncio.sleep(0.05)
        assert slow.running == 1, "the thread should still be running"
        # The next call waits for the abandoned thread, then gets the lock.
        await asyncio.wait_for(tool("hank_shock", HANK), 5)
        await asyncio.gather(running, queued, return_exceptions=True)

    asyncio.run(main())
    assert slow.runs == 2 and slow.most_at_once == 1


def test_a_dropped_connection_does_not_free_or_keep_the_lock(url, slow):
    slow.seconds = 2.0
    with pytest.raises(httpx.ReadTimeout):
        call(url, "obr_shock", SHOCK, timeout=0.3)
    assert slow.started.wait(5) and slow.running == 1
    reply, _ = call(url, "hank_shock", HANK, timeout=10)
    assert not reply["isError"] and slow.most_at_once == 1


def test_only_checked_tools_skip_the_model_lock():
    from policyengine_macro import threaded_mcp

    assert threaded_mcp.LOCK_FREE_TOOLS < GOLDEN_TOOLS
    assert GOLDEN_TOOLS - threaded_mcp.LOCK_FREE_TOOLS == {
        "calculate_household", "define_scenario_incidence", "dynamic_reform_impact",
        "forecast_uk", "frbus_shock", "frbus_shock_incidence", "hank_shock",
        "hank_shock_incidence", "household_reform_impact", "latest_shocks",
        "list_reform_parameters", "obr_shock", "population_reform_impact",
        "score_reform", "svar_inflation_incidence",
    }


def test_a_summary_takes_the_lock_only_until_its_package_is_loaded(monkeypatch):
    from policyengine_macro import threaded_mcp

    monkeypatch.setitem(threaded_mcp._FIRST_IMPORT, "frbus_summary", "json")
    assert not threaded_mcp.needs_model_lock("frbus_summary")
    monkeypatch.setattr(json.__spec__, "_initializing", True, raising=False)
    assert threaded_mcp.needs_model_lock("frbus_summary")
    monkeypatch.delitem(sys.modules, "json")
    assert threaded_mcp.needs_model_lock("frbus_summary")


def test_an_async_tool_returns_its_value():
    from policyengine_macro.threaded_mcp import ThreadedFastMCP

    server = ThreadedFastMCP("test")

    @server.tool()
    async def double(x: int) -> int:
        await asyncio.sleep(0)
        return 2 * x

    _, structured = asyncio.run(server.call_tool("double", {"x": 21}))
    assert structured == {"result": 42}


def test_the_published_tools_are_what_plain_fastmcp_would_publish():
    """Names, descriptions and input and output schemas are unchanged."""
    plain = FastMCP("policyengine-macro")
    for name in (t.name for t in asyncio.run(mcp_server.mcp.list_tools())):
        plain.add_tool(getattr(mcp_server, name))
    ours, theirs = (
        [t.model_dump() for t in asyncio.run(server.list_tools())]
        for server in (mcp_server.mcp, plain))
    assert ours == theirs


@pytest.mark.parametrize("tool,arguments", [
    ("list_model_capabilities", {}),
    ("get_model_status", {"model_id": "obr-macro"}),
    ("recommend_model", {"question_type": "forecast"}),
    ("list_reform_variables", {}),
    ("hank_summary", {}),
])
def test_the_client_gets_what_a_direct_call_returns(url, tool, arguments):
    direct = getattr(mcp_server, tool)(**arguments)
    assert not asyncio.iscoroutine(direct), "direct calls must stay synchronous"
    reply, _ = call(url, tool, arguments)
    got = payload(reply)
    for answer in (got, direct):
        if "provenance" in answer:
            answer["provenance"].pop("run_at")  # the time of the call
    assert got == json.loads(json.dumps(direct))
