"""All seven calls: direct against the model process; then a kill during a real solve."""
import asyncio, json, logging, os, signal, time
def strip(x):
    if isinstance(x, dict): return {k: strip(v) for k, v in x.items() if k != "run_at"}
    return [strip(v) for v in x] if isinstance(x, list) else x
async def main():
    from policyengine_macro import mcp_server as s, model_process as mp
    logging.getLogger().setLevel(logging.INFO)
    cans = json.load(open("/diag/can.json"))["canaries"]; tools = s.mcp._tool_manager
    async def go(c):
        try: return "ok", await tools.call_tool(c["tool"], c["args"])
        except Exception as e: return "error", str(e)
    direct = [await go(c) for c in cans]
    m = mp.run_models_in_own_process(s.mcp)
    for rnd in ("cold", "warm"):
        for c, d in zip(cans, direct):
            t = time.time(); r = await go(c)
            print("SAME", rnd, c["id"], strip(list(r)) == strip(list(d)), r[0], round(time.time() - t, 1), flush=True)
    pid = m._process.pid; os.kill(pid, signal.SIGKILL); m._process.join(5); await asyncio.sleep(.5)
    hank = next(c for c in cans if c["tool"] == "hank_shock")
    print("KILLIDLE", (await go(cans[4]))[0], flush=True)
    task = asyncio.create_task(go(hank)); await asyncio.sleep(4); os.kill(m._process.pid, signal.SIGKILL)
    print("KILLMID", await task, flush=True)
    r = await go(hank); print("AFTERKILL", r[0], strip(r[1]) == strip(direct[cans.index(hank)][1]), flush=True)
def alarms():
    """Any use of SIGALRM or setitimer in the installed packages and models."""
    import pathlib, re, site
    for root in [*site.getsitepackages(), "/m"]:
        for f in pathlib.Path(root).rglob("*.py"):
            t = f.read_text(errors="ignore")
            if re.search(r"SIGALRM|setitimer|signal\.alarm", t): print("ALARMUSE", f, flush=True)
async def limited():
    from policyengine_macro import mcp_server as s, model_process as mp
    cans = json.load(open("/diag/can.json"))["canaries"]; hank = next(c for c in cans if c["tool"] == "hank_shock")
    m = mp.ModelProcess(limit=4); await asyncio.wrap_future(m._ready); p = m._process
    try: print("LIMIT no error", await m.call("hank_shock", hank["args"]))
    except Exception as e: print("LIMIT", p.exitcode, e, flush=True)
    print("AFTERLIMIT", (await m.call("frbus_shock", next(c for c in cans if c["tool"] == "frbus_shock")["args"])).keys() != set(), flush=True)
if __name__ == "__main__": (alarms(), asyncio.run(main()), asyncio.run(limited()))
