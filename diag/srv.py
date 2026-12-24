"""serve() of modal_app.py without Modal, plus a monitor. MODE=uvicorn|modalwrap"""
import asyncio, faulthandler, os, resource, sys, threading, time
faulthandler.enable(all_threads=True)
T0=time.time()
def log(*a): print(f"[{time.time()-T0:7.1f}]",*a,file=sys.stderr,flush=True)
log("stack limit",resource.getrlimit(resource.RLIMIT_STACK),"threading.stack_size",threading.stack_size(),"recursion",sys.getrecursionlimit(),"cpus",os.cpu_count())
from policyengine_macro import core
from policyengine_macro.mcp_server import mcp
warm=[] if os.environ.get('PROC')=='1' else [core.svar_summary]
if os.environ.get("THREADED")=="1": warm.append(core.frbus_summary)
for w in warm:
    try: w()
    except Exception as e: log("warm failed",repr(e))
log("mcp class",type(mcp).__name__)
mcp.settings.stateless_http=True
from mcp.server.transport_security import TransportSecuritySettings
mcp.settings.transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False)
if os.environ.get("PROC")=="1":
    from policyengine_macro.model_process import run_models_in_own_process; run_models_in_own_process(mcp)
inner=mcp.streamable_http_app()
def rss():
    if os.environ.get("PROC")=="1":
        t=0
        for q in os.listdir("/proc"):
            if q.isdigit():
                try: t+=sum(int(l.split()[1]) for l in open(f"/proc/{q}/status") if l.startswith("VmRSS"))//1024
                except OSError: pass
        return {"VmRSS":t,"VmHWM":t,"thr":0}
    d=dict(l.split(":",1) for l in open("/proc/self/status") if ":" in l)
    return {k:int(d[k].split()[0])//1024 for k in ("VmRSS","VmHWM") if k in d}|{"thr":int(d["Threads"])}
lag={"max":0.0}
gil={"max":0.0}
async def lagger():
    while True:
        
        if os.environ.get('DUMP')=='1': faulthandler.dump_traceback_later(3,repeat=False)
        t=time.monotonic(); await asyncio.sleep(.05); lag["max"]=max(lag["max"],time.monotonic()-t-.05)
def gilwatch():   # a second thread: how long can it be starved of the GIL (Modal's heartbeat lives in one)
    while True:
        t=time.monotonic(); time.sleep(.05); gil["max"]=max(gil["max"],time.monotonic()-t-.05)
def report():
    while True:
        time.sleep(2); a,b=lag["max"],gil["max"]; lag["max"]=gil["max"]=0
        log("mon",rss(),f"loop_lag={a:.2f} thread_lag={b:.2f}")
started=False
async def app(scope,receive,send):
    global started
    if not started:
        started=True; asyncio.create_task(lagger())
        for f in (gilwatch,report): threading.Thread(target=f,daemon=True).start()
    if scope["type"]=="http" and scope["path"]=="/ok":
        await send({"type":"http.response.start","status":200,"headers":[]}); await send({"type":"http.response.body","body":b"ok"}); return
    await inner(scope,receive,send)
target=app
if os.environ.get("MODE")=="modalwrap":
    from modal._runtime import asgi as A
    A.current_function_call_id=lambda:"fc"; A.current_attempt_token=lambda:"at"
    class G:
        class get_data_in:
            @staticmethod
            async def aio(fc,at):
                r=REC.get(); await asyncio.sleep(__import__('random').uniform(.02,.5))  # Modal fetches the first message over the network
                while True:
                    m=await r(); yield m
                    if m["type"]=="http.disconnect": return
    import contextvars; REC=contextvars.ContextVar("r")
    fn,life=A.asgi_app_wrapper(app,G)
    boot={}
    async def wrapped(scope,receive,send):
        if scope["type"]=="lifespan":
            await receive(); boot["t"]=asyncio.create_task(life.background_task()); await life.lifespan_startup()
            await send({"type":"lifespan.startup.complete"}); await receive(); await send({"type":"lifespan.shutdown.complete"}); return
        REC.set(receive); s=dict(scope); s.pop("state",None)
        async for m in fn(s): await send(m)
    target=wrapped
import uvicorn
log("ready"); uvicorn.run(target,host="0.0.0.0",port=8000,log_level="info",access_log=False)
