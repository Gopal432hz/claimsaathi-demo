import asyncio, websockets, json, time, sys, os, subprocess, hashlib
import numpy as np
URL="wss://claimsaathi-579347442635.us-central1.run.app/ws?k=293a03aae186eef9339fbe8e"
def speech(text, voice="Kore"):
    f="/tmp/utt_"+hashlib.md5((text+voice).encode()).hexdigest()[:10]+".pcm"
    if not os.path.exists(f): subprocess.run(["python3","eval/tts.py","Say naturally in Hinglish: "+text,f,voice],check=True,capture_output=True)
    return np.frombuffer(open(f,"rb").read(),dtype=np.int16).astype(np.float32)
def noisy(x, kind, snr):
    if not kind: return x
    n=len(x)
    if kind=="white": nz=np.random.randn(n)
    elif kind=="street":  # low-frequency rumble + random bursts
        w=np.random.randn(n); nz=np.convolve(w,np.ones(40)/40,"same")*4
        for _ in range(n//16000): i=np.random.randint(0,max(1,n-4000)); nz[i:i+3000]+=np.random.randn(len(nz[i:i+3000]))*3
    elif kind=="tv":  # babble: other speech overlaid
        o=speech("Aaj ki taaza khabar, sarkar ne naye bajat ka elaan kiya hai aur share bazaar mein tezi dekhi gayi","Puck")
        nz=np.tile(o,(n//len(o))+1)[:n]
    p=lambda a: np.mean(a**2)+1e-9
    nz=nz*np.sqrt(p(x)/(p(nz)*10**(snr/10)))
    return np.clip(x+nz,-32768,32767)
async def call(turns, kind=None, snr=15, label=""):
    out={"turns":[],"cost_inr":None}
    async with websockets.connect(URL,open_timeout=30,max_size=None) as ws:
        state={"audio_t":time.time(),"lat":[],"texts":[],"traces":[],"cost":None,"err":None,"n_audio":0}
        async def reader():
            try:
                async for m in ws:
                    if isinstance(m,bytes): state["audio_t"]=time.time(); state["n_audio"]+=1
                    else:
                        d=json.loads(m)
                        if "latency_ms" in d: state["lat"].append(d["latency_ms"])
                        if d.get("role") and not d.get("partial",True): state["texts"].append((d["role"],d["text"]))
                        if "trace" in d: state["traces"].append(d["trace"])
                        if "cost_inr" in d: state["cost"]=d["cost_inr"]
                        if d.get("error"): state["err"]=d["error"]
            except Exception as e: state["err"]=repr(e)[:60]
        r=asyncio.create_task(reader())
        async def settle(minwait=3.0,maxwait=40):
            t0=time.time()
            while time.time()-t0<maxwait:
                await ws.send(b"\0"*3200); await asyncio.sleep(0.1)
                if time.time()-t0>minwait and time.time()-state["audio_t"]>2.5: return
        await settle(6,25)  # greeting
        for t in turns:
            pcm=noisy(speech(t),kind,snr).astype(np.int16).tobytes()
            n0=(len(state["texts"]),len(state["traces"]),len(state["lat"]))
            try:
                for i in range(0,len(pcm),3200): await ws.send(pcm[i:i+3200]); await asyncio.sleep(0.1)
                pass
            except Exception as e:
                out["dropped_at"]=t; out["err"]=state["err"]; out["cost_inr"]=state["cost"]; return out
            sent_end=time.time(); a0=state["n_audio"]; print("sent",t[:30],flush=True)
            while state["n_audio"]==a0 and time.time()-sent_end<45:
                await ws.send(b"\0"*3200); await asyncio.sleep(0.1)
            first=time.time()-sent_end if state["n_audio"]>a0 else None
            print("first",first,flush=True); state["audio_t"]=time.time(); await settle(2,40)
            state.setdefault("fa",[]).append(first)
            out["turns"].append({"say":t,"heard":[x[1] for x in state["texts"][n0[0]:] if x[0]=="user"],"reply":[x[1] for x in state["texts"][n0[0]:] if x[0]=="agent"],"tools":[(x["tool"],x["result"].get("source") or ("ok" if not x["result"].get("error") else x["result"]["error"])) for x in state["traces"][n0[1]:]],"lat_ms":state["lat"][n0[2]:],"first_audio_s":state["fa"][-1]})
        out["cost_inr"]=state["cost"]; out["err"]=state["err"]
        await ws.send("end"); r.cancel()
    return out
if __name__=="__main__":
    arcs={"A":["Mera policy number S H ek zero zero ek hai, aur meri date of birth bara April unnees sau nabbe hai. Mere claim ka status kya hai?",
         "Mere paas ek pre-existing condition hai, diabetes. Kya wo covered hai?"],
      "B":["Mera policy number S H ek zero zero ek hai, aur meri date of birth bara April unnees sau nabbe hai. Mujhe nominee change karna hai. Naya nominee Rahul Mehta hai.",
         "Haan, bilkul sahi hai, confirm kar do.","Mera O T P chaar paanch teen do hai, aap verify kar lijiye."]}
    k=sys.argv[1]
    r=asyncio.run(call(arcs[k]))
    json.dump(r,open(f"/tmp/arc_{k}.json","w"),ensure_ascii=False,indent=1)
    for t in r["turns"]: print(json.dumps(t,ensure_ascii=False)[:700])
    print("cost",r["cost_inr"],r.get("err"),r.get("dropped_at"))
