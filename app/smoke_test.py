"""Text-in smoke test of the ADK live agent (audio out, transcripts + tool trace + timing)."""
import asyncio, time, sys
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.genai import types
from agent import root_agent, LIVE_MODEL
import tools_impl

async def main(turns):
    ss = InMemorySessionService(); r = Runner(app_name="t", agent=root_agent, session_service=ss)
    await ss.create_session(app_name="t", user_id="u", session_id="s")
    q = LiveRequestQueue()
    cfg = RunConfig(streaming_mode=StreamingMode.BIDI, response_modalities=["AUDIO"],
        input_audio_transcription=types.AudioTranscriptionConfig(), output_audio_transcription=types.AudioTranscriptionConfig())
    print("model", LIVE_MODEL)
    usage=[]
    t0 = time.time(); first = None; out = []; audio = 0; audio_turn = 0; idx = 0
    q.send_content(types.Content(role="user", parts=[types.Part(text=turns[0])])); idx = 1
    async for ev in r.run_live(user_id="u", session_id="s", live_request_queue=q, run_config=cfg):
        if ev.content and ev.content.parts:
            for p in ev.content.parts:
                if p.inline_data and p.inline_data.data:
                    audio += len(p.inline_data.data); audio_turn += 1
                    if first is None: first = time.time() - t0
        if ev.usage_metadata: usage.append(ev.usage_metadata)
        if ev.output_transcription and ev.output_transcription.text: out.append(ev.output_transcription.text)
        if ev.turn_complete and not out and not audio_turn:
            continue
        if ev.turn_complete:
            audio_turn = 0
            print("AGENT:", "".join(out)); out = []
            if idx < len(turns):
                q.send_content(types.Content(role="user", parts=[types.Part(text=turns[idx])])); idx += 1
            else:
                q.close(); break
    print("first_audio_s", first, "audio_bytes", audio)
    if usage:
        u=usage[-1]; print("USAGE_LAST", u.model_dump(exclude_none=True)); print("n_usage_events", len(usage))
    print("wall_s", time.time()-t0)
    for t in tools_impl.TRACE: print("TOOL", t["tool"], t["args"], str(t["result"])[:150])

asyncio.run(main(sys.argv[1:]))
