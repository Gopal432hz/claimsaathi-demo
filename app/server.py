"""FastAPI bridge: browser mic (PCM16 16k) <-> ADK run_live <-> Gemini Live. Serves the UI."""
import os, json, asyncio, base64, time, logging, traceback
log = logging.getLogger('claimsaathi'); logging.basicConfig(level=logging.INFO)
from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi import Request
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.genai import types
from agent import root_agent
import tools_impl

# ADK only treats Gemini 3.x Live models as 'new style' (send_realtime_input(audio=...), tool turns).
# gemini-4-live needs the same handling, otherwise mic audio is sent via the deprecated media= path and never answered.
from google.adk.utils import model_name_utils as _mnu
_orig_3x = _mnu._is_gemini_3_x_live
_mnu._is_gemini_3_x_live = lambda m: _orig_3x(m) or "gemini-4-live" in (m or "")

app = FastAPI()
sessions = InMemorySessionService()
runner = Runner(app_name="claimsaathi", agent=root_agent, session_service=sessions)
UI = os.path.join(os.path.dirname(__file__), "..", "ui", "index.html")
# Prices are read from env so they stay as confirmed on Google's price page; never hard-coded guesses.
USD_PER_M_IN = float(os.environ.get("USD_PER_M_AUDIO_IN_TOKENS", "3.0"))
USD_PER_M_OUT = float(os.environ.get("USD_PER_M_AUDIO_OUT_TOKENS", "12.0"))
USD_INR = float(os.environ.get("USD_INR", "90"))

ACCESS_CODE = os.environ.get("ACCESS_CODE", "")
JUDGE_CODE = os.environ.get("JUDGE_CODE", "")
# Hard spend guard. Cap is on the app's own conservative cost estimate (audio token prices x usage, context re-counted each turn).
# Two separate pools: the owner pool (CAP_INR) and a judge pool (JUDGE_CAP_INR) with its own code, so judge traffic cannot eat the owner budget.
# SPEND_BASELINE_INR covers earlier testing before this counter existed. Counters live in memory: run with max-instances=1, min-instances=1.
CAP_INR = float(os.environ.get("CAP_INR", "500"))
JUDGE_CAP_INR = float(os.environ.get("JUDGE_CAP_INR", "1200"))
SPEND = {"inr": float(os.environ.get("SPEND_BASELINE_INR", "30")), "calls": 0, "active": 0, "blocked": 0}
SPEND_J = {"inr": float(os.environ.get("JUDGE_BASELINE_INR", "0")), "calls": 0, "active": 0, "blocked": 0}
MAX_CALL_SECONDS = int(os.environ.get("MAX_CALL_SECONDS", "480"))
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT", "6"))
def role(k):
    if ACCESS_CODE and k == ACCESS_CODE: return "owner"
    if JUDGE_CODE and k == JUDGE_CODE: return "judge"
    return "owner" if not ACCESS_CODE and not JUDGE_CODE else None
def pool(r): return (SPEND_J, JUDGE_CAP_INR) if r == "judge" else (SPEND, CAP_INR)
def cap_hit(r="owner"):
    p, c = pool(r); return p["inr"] >= c
def allowed(k): return role(k) is not None

@app.get("/")
def index(k: str = ""):
    if not allowed(k): return PlainTextResponse("Not found", status_code=404)
    return FileResponse(UI)

@app.get("/spend")
def spend(k: str = ""):
    r = role(k)
    if r is None: return PlainTextResponse("Not found", status_code=404)
    p, c = pool(r)
    return {**p, "pool": r, "cap_inr": c, "cap_hit": cap_hit(r)}

@app.get("/healthz")
def healthz(): return {"ok": True}

@app.websocket("/ws")
async def ws(sock: WebSocket):
    if not allowed(sock.query_params.get("k", "")):
        await sock.close(code=1008); return
    await sock.accept()
    R = role(sock.query_params.get("k", "")); S, _CAP = pool(R)
    if cap_hit(R) or S["active"] >= MAX_CONCURRENT:
        S["blocked"] += 1
        msg = "Demo budget reached. This demo is paused." if cap_hit(R) else "Demo is busy, please try again in a minute."
        await sock.send_text(json.dumps({"role": "agent", "text": msg, "partial": False, "error": "cap" if cap_hit(R) else "busy"}))
        await sock.close(code=1013); return
    S["active"] += 1; S["calls"] += 1; t_start = time.time(); prev_inr = {"v": 0.0}
    sid = f"s{int(time.time()*1000)}"
    await sessions.create_session(app_name="claimsaathi", user_id="demo", session_id=sid)
    q = LiveRequestQueue()
    cfg = RunConfig(
        streaming_mode=StreamingMode.BIDI,
        response_modalities=["AUDIO"],
        realtime_input_config=types.RealtimeInputConfig(
            activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
            automatic_activity_detection=types.AutomaticActivityDetection(
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                prefix_padding_ms=120, silence_duration_ms=700)),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=os.environ.get("VOICE_NAME", "Aoede")))),
    )
    t_last_user_audio = {"t": None}; first_audio = {"done": False}; tok = {"in": 0, "out": 0}
    if os.environ.get('GREET','content')=='content': q.send_content(types.Content(role="user", parts=[types.Part(text="[Call connected. Greet in ONE short sentence only, exactly like: 'Namaste, main ClaimSaathi, Suraksha Health se. Kaise madad kar sakti hoon?' Then stop and wait.]")]))
    async def up():
        while True:
            m = await sock.receive()
            if m.get("bytes"):
                t_last_user_audio["t"] = time.time(); first_audio["done"] = False
                q.send_realtime(types.Blob(data=m["bytes"], mime_type="audio/pcm;rate=16000"))
            elif m.get("text") == "end": q.close(); return
            elif m.get("type") == "websocket.disconnect": q.close(); return
    stop = {"v": False}
    async def down_once():
        n = 0
        async for ev in runner.run_live(user_id="demo", session_id=sid, live_request_queue=q, run_config=cfg):
            if getattr(ev, "interrupted", False):
                log.info("barge-in: model turn interrupted (sid=%s)", sid)
                await sock.send_text(json.dumps({"interrupted": True}))
            if ev.content and ev.content.parts:
                for p in ev.content.parts:
                    if p.inline_data and p.inline_data.data:
                        if not first_audio["done"] and t_last_user_audio["t"]:
                            first_audio["done"] = True
                            await sock.send_text(json.dumps({"latency_ms": int((time.time()-t_last_user_audio["t"])*1000)}))
                        await sock.send_bytes(p.inline_data.data)
            if ev.input_transcription and ev.input_transcription.text:
                await sock.send_text(json.dumps({"role": "user", "text": ev.input_transcription.text, "partial": not ev.input_transcription.finished}))
            if ev.output_transcription and ev.output_transcription.text:
                await sock.send_text(json.dumps({"role": "agent", "text": ev.output_transcription.text, "partial": not ev.output_transcription.finished}))
            um = getattr(ev, "usage_metadata", None)
            if um:
                tok["in"] += um.prompt_token_count or 0; tok["out"] += um.candidates_token_count or 0
                inr = (tok["in"]*USD_PER_M_IN + tok["out"]*USD_PER_M_OUT)/1e6*USD_INR
                S["inr"] += max(0.0, inr - prev_inr["v"]); prev_inr["v"] = inr
                await sock.send_text(json.dumps({"cost_inr": inr, "tokens": tok}))
                if cap_hit(R) or time.time() - t_start > MAX_CALL_SECONDS:
                    await sock.send_text(json.dumps({"role": "agent", "text": "Demo budget or call time limit reached. Ending call.", "partial": False, "error": "cap"}))
                    stop["v"] = True; q.close(); await sock.close(code=1013); return
            while tools_impl.TRACE:
                await sock.send_text(json.dumps({"trace": tools_impl.TRACE.pop(0)}))
    async def down():
        tries = 0
        while not stop["v"]:
            t0 = time.time()
            try:
                await down_once()
                log.warning("live session ended without error after %.1fs (sid=%s)", time.time()-t0, sid)
            except Exception as e:
                log.error("live session error after %.1fs (sid=%s): %r\n%s", time.time()-t0, sid, e, traceback.format_exc()[-1500:])
            if stop["v"] or up_task["done"]: return
            tries += 1
            if tries > 3:
                await sock.send_text(json.dumps({"role": "agent", "text": "Connection lost. Please press End call and Start call again.", "partial": False, "error": "dropped"})); return
            log.warning("restarting live session, try %d (sid=%s)", tries, sid)
            await asyncio.sleep(0.3)
    up_task = {"done": False}
    async def up_wrap():
        try: await up()
        finally: up_task["done"] = True
    try:
        await asyncio.gather(up_wrap(), down(), return_exceptions=True)
    finally:
        S["active"] -= 1
