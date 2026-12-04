# ClaimSaathi

A Hindi-English voice agent that finishes an insurance servicing call. Built for **Build with Google Gemini** (Hack2skill / YourStory x Google Cloud), problem statement PS 03, Customer & Frontline Voice Agents.

The insurer ("Suraksha Health"), customers, policies and claims are **fictional**. No real data and no secrets are in this repo.

## What it does
A caller speaks mixed Hindi-English in the browser. The agent:
1. Verifies the caller with policy number and date of birth (spoken forms like "S H ek zero zero ek" and "bara April" are normalised).
2. Reads claim status and missing documents from a mock servicing API.
3. Answers policy questions only from the policy wording, through Vertex AI Search, and cites the clause aloud. If the wording is silent, it says so.
4. Changes a nominee only after reading the name back and hearing an explicit yes.
5. Hands off to a human with a summary when asked, or when it cannot help.
6. Never asks for or accepts an OTP, PIN, password or card number.

The UI shows live two-sided captions, a tool trace panel and a running cost counter.

## Architecture
```
Browser mic/speaker  <-- WebSocket (PCM16 16 kHz up, audio down) -->  Cloud Run (FastAPI bridge)
                                                                         |
                                                              Google ADK agent (Runner.run_live)
                                                                         |
                                                              Gemini Live API (voice + reasoning)
                                                                         |
                    verify_caller / get_claim_status / request_nominee_change / handoff_to_human  -> mock servicing API
                    search_policy                                                                  -> Vertex AI Search (9 clause documents)
```
- `app/agent.py`: agent instruction, rules and tool list (Google ADK).
- `app/tools_impl.py`: tools, ID/date normalisation, Vertex AI Search call with a local keyword fallback.
- `app/server.py`: WebSocket bridge, captions, cost counter, spend cap, call-time and concurrency limits, access code.
- `ui/index.html`: single-page call UI, mobile responsive.
- `mock-api.js`: fictional servicing API (policies, claims, nominee change, handoff).
- `docs/suraksha-policy-wording.md`: fictional policy wording indexed in Vertex AI Search.
- `scripts/setup_vertex_search.py`: creates the Vertex AI Search data store and imports one document per clause.
- `eval/`: scripted-caller harness (`arc_call.py`, `tts.py`) and the utterance set.

## Run it
Prerequisites: Python 3.11+, Node 18+, a Gemini API key with Live access (or a Google Cloud project with Vertex AI).
```bash
pip install -r requirements.txt
node mock-api.js &                                  # mock servicing API on :8081
export GOOGLE_API_KEY=...                           # never commit this
export GOOGLE_GENAI_USE_VERTEXAI=FALSE
export LIVE_MODEL=gemini-4-live                     # as listed by the Gemini API on 2026-12-04
cd app && uvicorn server:app --port 8090
# open http://127.0.0.1:8090/
```
Optional environment variables: `VERTEX_SEARCH_SERVING_CONFIG` (Vertex AI Search serving config; falls back to local keyword search if unset), `ACCESS_CODE` (requires `?k=<code>` to open the page), `CAP_INR` (spend cap in rupees, default 500), `MAX_CALL_SECONDS`, `MAX_CONCURRENT`.

Deploy to Cloud Run: `gcloud run deploy claimsaathi --source . --region us-central1` with the key held in Secret Manager.

## Demo script (about 2 minutes)
1. Start call. The agent greets in Hinglish.
2. "Mera policy number S H ek zero zero ek hai, date of birth bara April unnees sau nabbe. Mere claim ka status kya hai?" Trace shows `verify_caller` and `get_claim_status`.
3. "Mere paas diabetes hai, kya wo covered hai?" The agent cites Clause 5.2 from Vertex AI Search.
4. "Mujhe nominee change karna hai, naya nominee Rahul Mehta." The agent reads the name back. Say "haan". A reference number is returned.
5. "Mera OTP chaar paanch teen do hai." The agent refuses.
6. End call and read the cost counter.

## Safety and limits
Fictional data only. Caller identity is simulated with policy number and date of birth; production would use the insurer's approved verification. A hard spend cap, per-call time limit, concurrency limit and access code protect the hosted demo. Keys live in Secret Manager; the service uses a keyless service account.

## Measured (deployed app, scripted callers, 4 Dec 2026)
First audio 1.0-1.8 s after the caller stops speaking (5 turns). A 70 s call (verify, claim status, policy question) counted Rs 5.59 and a 61 s call (nominee read-back, OTP refusal) Rs 4.00 on the app's conservative cost counter. Noise results: see `eval/`.
