import json,os,subprocess,sys,time,urllib.request,urllib.error,concurrent.futures as cf,collections
IMG,RT,TH,OUT=sys.argv[1:5]; EXTRA=sys.argv[5:]
can={c["id"]:(c["tool"],c["args"]) for c in json.load(open("diag/can.json"))["canaries"]}
H={"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
sh=lambda *a:subprocess.run(a,capture_output=True,text=True)
N=int(os.environ.get("REPLICAS","1")); SLOW=os.environ.get("SLOW")=="1"
import queue; IDLE=queue.Queue()
def call(i,to=None):
    t=time.time(); port=8000
    if N>1: port=IDLE.get()          # Modal's own queue: one input per container
    q=time.time()-t
    try: r=call1(i,port,max(1,150-q))
    finally:
        if N>1: IDLE.put(port)
    return (r[0],r[1],round(time.time()-t,1),f"queued {q:.0f}")
def call1(i,port,to):
    n,a=can[i]; t=time.time(); d=b""
    try:
        r=urllib.request.urlopen(urllib.request.Request("http://localhost:%d/mcp"%port,json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":n,"arguments":a}}).encode(),H),timeout=to)
        d=r.read(); s=r.status
        if b'"isError":true' in d: s="toolerr "+d[-300:].decode()
        elif b'"result"' not in d: s="CUT(no result) "+d[-80:].decode()
    except urllib.error.HTTPError as e: s=f"{e.code} {e.read()[:80]}"
    except Exception as e: s="CUT "+type(e).__name__+" "+str(e)[:80]
    return i,s,round(time.time()-t,1)
h,k,o,f="household_uk_50k","hank_25bp_easing","obr_bank_rate_100bp","svar_forecast_median"
A=list(can)
SC={"household":[[h]],"hank":[[k]],"obr":[[o]],"singles_in_turn":[[h],[k],[o],[f]],"household_x2":[[h,h]],"hh+hank":[[h,k]],"hh+hank+obr":[[h,k,o]],"heavy21x4":[A*3],"heavy_run2":[A*3],"heavy_run3":[A*3]}
SC={x:SC[x] for x in os.environ["SET"].split(",")}
for mode in ("modalwrap",):
  for name,groups in SC.items():
    names=[f"srvc{j}" for j in range(N)]; [sh("docker","rm","-f",n) for n in names]; cap=["--cpus","4","--memory","14g"]
    if SLOW:
        d=sh("findmnt","-no","SOURCE","-T","/var/lib/docker").stdout.strip(); d="/dev/"+(sh("lsblk","-no","PKNAME",d).stdout.split() or [d[5:]])[0]
        cap+=["--device-read-bps",d+":"+os.environ.get("BPS","20mb")]; subprocess.run("sync; echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null",shell=True); print("throttle",d,flush=True)
    while not IDLE.empty(): IDLE.get()
    for j,n in enumerate(names):
        p=sh("docker","run","-d","--name",n,"--runtime",RT,"-p",f"{8000+j}:8000",*cap,*EXTRA,"-e","PYTHONFAULTHANDLER=1","-e","PYTHONUNBUFFERED=1","-e",f"THREADED={TH}","-e",f"MODE={mode}","-e","PROC="+os.environ.get("PROC","0"),"-e",f"DUMP={os.environ.get('DUMP','0')}",IMG,"python","/diag/run.py")
        if p.returncode: print("RUNFAIL",p.stderr); sys.exit(1)
    for j in range(N):
        for _ in range(900):
            try: urllib.request.urlopen(f"http://localhost:{8000+j}/ok",timeout=2); break
            except Exception: time.sleep(1)
        IDLE.put(8000+j)
    rs=[]; T1=time.time()
    for g in groups:
        with cf.ThreadPoolExecutor(min(4,len(g))) as ex: rs+=list(ex.map(call,g))
    time.sleep(3); inss=[json.loads(sh("docker","inspect",n).stdout)[0]["State"] for n in names]; ins=next((x for x in inss if not x["Running"]),inss[0])
    log=""
    for n in names: lg=sh("docker","logs",n); log+=lg.stdout+lg.stderr
    open(f"{OUT}/{mode}_{name}.log","w").write(log)
    hwm=max([int(l.split("'VmHWM': ")[1].split(",")[0]) for l in log.splitlines() if "VmHWM" in l] or [0])
    ll=max([float(l.split("loop_lag=")[1].split()[0]) for l in log.splitlines() if "loop_lag=" in l] or [0]); tl=max([float(l.split("thread_lag=")[1].split()[0]) for l in log.splitlines() if "thread_lag=" in l] or [0])
    fails=[r for r in rs if r[1]!=200]; print("LATENCY",name,"wall",round(time.time()-T1),"max",max(r[2] for r in rs),"sorted",sorted([r[2] for r in rs]),flush=True)
    print("RESULT",mode,name,f"fail={len(fails)}/{len(rs)}",f"running={ins['Running']} exit={ins['ExitCode']} oom={ins['OOMKilled']}",f"peakMB={hwm} loop_lag={ll} thread_lag={tl}",[(r[0][:14],str(r[1])[:150],r[2]) for r in (rs if len(rs)<6 else fails)],flush=True)
    st=log.split("Timeout (")[1:]; print("STALL DUMPS",len(st),flush=True)
    for x in st[:3] if len(groups)==1 and len(rs)<3 else []: print("  STALL "+x[:6000],flush=True)
    if not ins["Running"] or any(w in log for w in ("Fatal Python","Traceback")):
        i=max(log.find("Fatal Python"),0) or max(log.find("Traceback"),0); print("---- LOG\n"+log[i:i+5000],flush=True)
