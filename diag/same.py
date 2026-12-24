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
if __name__ == "__main__": asyncio.run(main())
