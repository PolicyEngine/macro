import json,os,subprocess,sys,time,urllib.request,urllib.error,concurrent.futures as cf,collections
IMG,RT,TH,OUT=sys.argv[1:5]; EXTRA=sys.argv[5:]
can={c["id"]:(c["tool"],c["args"]) for c in json.load(open("diag/can.json"))["canaries"]}
H={"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
sh=lambda *a:subprocess.run(a,capture_output=True,text=True)
def call(i,to=145):
    n,a=can[i]; t=time.time(); d=b""
    try:
        r=urllib.request.urlopen(urllib.request.Request("http://localhost:8000/mcp",json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":n,"arguments":a}}).encode(),H),timeout=to)
        d=r.read(); s=r.status
        if b'"isError":true' in d: s="toolerr "+d[-300:].decode()
        elif b'"result"' not in d: s="CUT(no result) "+d[-80:].decode()
    except urllib.error.HTTPError as e: s=f"{e.code} {e.read()[:80]}"
    except Exception as e: s="CUT "+type(e).__name__+" "+str(e)[:80]
    return i,s,round(time.time()-t,1)
h,k,o,f="household_uk_50k","hank_25bp_easing","obr_bank_rate_100bp","svar_forecast_median"
A=list(can)
SC={"household":[[h]],"hank":[[k]],"obr":[[o]],"singles_in_turn":[[h],[k],[o],[f]],"household_x2":[[h,h]],"hh+hank":[[h,k]],"hh+hank+obr":[[h,k,o]],"heavy21x4":[A*3]}
SC={x:SC[x] for x in os.environ["SET"].split(",")}
for mode in ("modalwrap",):
  for name,groups in SC.items():
    sh("docker","rm","-f","srvc"); cap=["--cpus","4","--memory","14g"]
    p=sh("docker","run","-d","--name","srvc","--runtime",RT,"-p","8000:8000",*cap,*EXTRA,"-e","PYTHONFAULTHANDLER=1","-e","PYTHONUNBUFFERED=1","-e",f"THREADED={TH}","-e",f"MODE={mode}",IMG,"python","/diag/srv.py")
    if p.returncode: print("RUNFAIL",p.stderr); sys.exit(1)
    for _ in range(240):
        try: urllib.request.urlopen("http://localhost:8000/ok",timeout=2); break
        except Exception: time.sleep(1)
    rs=[]
    for g in groups:
        with cf.ThreadPoolExecutor(min(4,len(g))) as ex: rs+=list(ex.map(call,g))
    ins=json.loads(sh("docker","inspect","srvc").stdout)[0]["State"]
    lg=sh("docker","logs","srvc"); log=lg.stdout+lg.stderr
    open(f"{OUT}/{mode}_{name}.log","w").write(log)
    hwm=max([int(l.split("'VmHWM': ")[1].split(",")[0]) for l in log.splitlines() if "VmHWM" in l] or [0])
    ll=max([float(l.split("loop_lag=")[1].split()[0]) for l in log.splitlines() if "loop_lag=" in l] or [0]); tl=max([float(l.split("thread_lag=")[1].split()[0]) for l in log.splitlines() if "thread_lag=" in l] or [0])
    fails=[r for r in rs if r[1]!=200]; 
    print("RESULT",mode,name,f"fail={len(fails)}/{len(rs)}",f"running={ins['Running']} exit={ins['ExitCode']} oom={ins['OOMKilled']}",f"peakMB={hwm} loop_lag={ll} thread_lag={tl}",[(r[0][:14],str(r[1])[:150],r[2]) for r in (rs if len(rs)<6 else fails)],flush=True)
    st=log.split("Timeout (")[1:]; print("STALL DUMPS",len(st),flush=True)
    for x in st[:3] if len(groups)==1 and len(rs)<3 else []: print("  STALL "+x[:2500],flush=True)
    if not ins["Running"] or any(w in log for w in ("Fatal Python","Traceback")):
        i=max(log.find("Fatal Python"),0) or max(log.find("Traceback"),0); print("---- LOG\n"+log[i:i+5000],flush=True)
