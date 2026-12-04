# LifeCall: Tech Stack

_Status: agreed 2 Dec 2026 (v1). Read `SCOPE.md` for what is built and `REFERENCE_PROJECTS.md` for what is reused. Model and library facts were checked against Google and LiveKit docs on 2 Dec 2026 (sources at the end). Anything marked **(test)** is settled by a Day-1 test, and anything marked **(verify)** must be checked before relying on it._

## 1. Summary
| Layer | Choice | Status |
|---|---|---|
| Voice framework | LiveKit Agents 1.8.x (Python) on LiveKit Cloud, with `livekit-plugins-google` ≥ 1.8.5 | Decided |
| Phone line | Twilio Elastic SIP trunk (Singapore edge) into LiveKit SIP. The trunk is reused from SevaMitra/AgentHire | Decided (check the trunk still exists) |
| **LifeCall's side of a call** | **Two Gemini candidates:** (A) cascade: Google speech-to-text → Gemini Flash in the AgentHire engine → Google text-to-speech; (B) Gemini Live `gemini-3.8-live`. **Sarvam is the backup** for speech. | **(test)** Day 1, §3 |
| Simulated blood banks | Gemini Live `gemini-3.8-live`, one persona per call, joining the call room as the "facility" | Decided |
| Request parser, call-result writer, verifier | Gemini structured output on Vertex AI | Decided; model **(test)** §4 |
| Orchestrator | Google ADK (Python) agent with guarded tools. It's built and tested in the back end, then deployed to **Vertex AI Agent Engine** on Sunday (1.5 h block; the in-process runner is the fallback) | Decided |
| Model access | **Vertex AI / Gemini Enterprise Agent Platform** (billed to the $100 credit), service-account auth | Decided |
| Back end | FastAPI, events to the browser over SSE (AgentHire pattern) | Decided |
| Database | **Firestore (Native mode) for everything** | Decided |
| Front end | React 19 + Vite + TypeScript + zustand + Leaflet (AgentHire web, re-skinned as the coordinator console) | Decided |
| SMS hand-off | Twilio SMS (to the builder's phone in test mode) | Decided |
| Hosting | **One Compute Engine VM** in Mumbai (`asia-south1`): back end + voice worker + built web, behind Caddy HTTPS, with systemd | Decided |
| Python / Node | Python 3.12 with `uv`; Node for the web build | Decided |

## 2. Voice
### Phone and rooms
- Reuse the Twilio number, the Elastic SIP trunk and the LiveKit outbound trunk. `sevamitra-main/scripts/setup_phone.py --check` verifies them; re-run it without `--check` only if they are gone.
- **Caller ID:** the Twilio US number, shown as +1 on Indian phones. Acceptable in test mode.
- **One LiveKit room per call** (`call-<call_id>`). The dial order is AgentHire's:
  1. Create the room.
  2. Dispatch the agent.
  3. Wait for the agent to join.
  4. `create_sip_participant`.
- **Simulated calls** use the same room. Instead of dialling a phone, the back end dispatches a second agent (`lifecall-facility`, a Gemini Live persona) into it. LifeCall's caller agent has to accept an agent participant as the other side, not just a SIP one **(verify the `wait_for_participant` kind filter)**.
- **Concurrency:** 6 calls means 6 caller-agent sessions plus up to 5 persona sessions on LiveKit Cloud. **(verify the plan's concurrent agent-session and SIP limits on Day 1.)**

### Turn-taking (starting values, proven on phone calls in AgentHire/SevaMitra)
| Setting | Value |
|---|---|
| End-of-turn wait on phone | 0.8 s min, 1.5 s max |
| Interruption | Local VAD, ≥ 0.8 s and ≥ 2 words; backchannels ("haan", "ఆ", "ok", "ji") never interrupt |
| Greeting | Prepared while the phone rings. Spoken 1.0 s after pickup; it cannot be interrupted |
| Noise cancellation | `BVCTelephony` on phone legs |
| Prewarm | Silero VAD, TLS context, heavy imports (avoids stalls mid-call) |

These apply to candidate A (cascade). With candidate B, Gemini Live does its own turn detection, so the settings that apply are the ones its model exposes.

## 3. Day-1 voice test (decides LifeCall's side of the call)
**The same test for every candidate.** A 3-question `blood_bank_availability` call to the builder's phone, once in Telugu and once in Hindi. The builder answers with a scripted mix of: a number word ("moodu units" / "teen unit"), an English word, a time ("rendu gantala varaku"), and one language switch.

| # | Candidate | Speech-to-text | Brain | Text-to-speech |
|---|---|---|---|---|
| A1 | Gemini cascade | `gemini-3.5-transcribe-live` (Telugu marked experimental) | Gemini 3.8 Flash in the AgentHire engine | Chirp 3 HD (te-IN, hi-IN) |
| A2 | Gemini cascade | Chirp 3 STT (Telugu in preview; **verify streaming**) | same | same |
| B | Gemini Live | `gemini-3.8-live` input transcription | `gemini-3.8-live` | `gemini-3.8-live` native audio |
| S | Sarvam backup | `saaras:v4` codemix (proven) | Gemini 3.8 Flash in the engine | `bulbul` voices (proven) |

**How to decide, in order:**
1. **Transcript accuracy** of the builder's answers: every answer correct, in the right script, with numbers intact. Grounding depends on it, so a candidate that garbles Telugu is out whatever its speed.
2. **Tool calls** work in Telugu and Hindi (SevaMitra saw small models skip tools on Indian-language input).
3. **Latency**, from the person stopping to the agent's voice. Target ≤ 2 s; AgentHire's cascade managed about 1.8 s.
4. Voice quality and naturalness in Telugu.

**Fallbacks:**
- If B's transcript is good, B can be the demo voice, with the engine's kinds turned into its system instructions and tools.
- If B's transcript is weak but its conversation is good, try **B plus a separate transcriber** on the caller's audio track, used only for the evidence transcript **(verify LiveKit supports this with a realtime model)**.
- Otherwise use A.
- Sarvam (S) replaces Google speech only if A1 and A2 both fail on Telugu.

**What each choice means for the code:**
- With **A**, AgentHire's worker is kept as it is (no model in `AgentSession`; every turn goes through `TextConversation`), so text evals test exactly what runs on calls.
- With **B**, the worker uses `google.realtime.RealtimeModel`. Guards move into the function-call handlers, and the evals test the prompt and tools on a text model, not the identical code path.

## 4. Models (Vertex AI)
| Use | Model (as of 2 Dec 2026) | Notes |
|---|---|---|
| Conversation (candidate A) | `gemini-3.8-flash` (Stable) | Streamed, with tools. Fallback: `gemini-3.5-flash-lite` if latency is too high |
| Live voice (candidate B) and simulated blood banks | `gemini-3.8-live` (GA, recommended) | Function calling; input/output transcription; te-IN and hi-IN listed. Phone audio (8 kHz) untested |
| Request parser, call-result writer, verifier | `gemini-3.8-flash` or `gemini-4-hydrogen` **(test)** | Google recommends Gemini 4 Hydrogen for new projects; its GA/preview status is unclear **(verify)**. Pick by accuracy on the eval transcripts |
| ADK orchestrator | `gemini-3.8-flash` | Tool calling |

- **Model IDs live in `.env`**, never in code. Avoid `gemini-2.5-*`: `gemini-2.5-flash` and `-pro` shut down on 1 Dec 2026.
- **Vertex locations (probed 4 Dec 2026 from Hyderabad, project `lifecall-hack-0412`):**

  | Model | Served in | Not served in | Timing (short Telugu sentence) |
  |---|---|---|---|
  | `gemini-3.8-live` | **asia-south1**, us-central1 (Live API only) | global, asia-southeast1 | Measured in the Day-1 call test |
  | `gemini-3.8-flash` | **global only** | asia-south1, asia-southeast1, us-central1 | 1.5–2.2 s for the full reply with `thinkingLevel: LOW`. The first call with default thinking took 7.7 s (84 thought tokens) |
  | `gemini-3.5-flash-lite` | **asia-south1**, global | asia-southeast1, us-central1 | 0.85–1.4 s for the full reply in asia-south1 |
  | `gemini-3.5-transcribe-live` | **global only** (Live API only) | asia-south1, asia-southeast1, us-central1 | Measured in the Day-1 call test |

- **Settings that follow from this:**
  - **Location per model in `.env`:** `LIVE_LOCATION=asia-south1`, `FLASH_LOCATION=global`, `LITE_LOCATION=asia-south1`, `TRANSCRIBE_LOCATION=global`.
  - **The conversation always sets `thinkingLevel: LOW`** and streams. Default thinking is far too slow for a phone turn.
  - **The Day-1 test adds Flash-Lite (Mumbai) as the cascade's conversation model.** It's faster, but it must pass the tool-calling check in te/hi (SevaMitra lesson).
  - **Option B (Gemini Live in Mumbai) has the shortest network path.** Option A1 goes through the global endpoint for both transcription and Flash.
  - Every Vertex call from Windows PowerShell 5.1 needs `[Net.ServicePointManager]::Expect100Continue = $false`, or Google's front end answers 417. This affects only manual tests; Python clients are fine.

## 5. Orchestrator (ADK)
- One ADK `LlmAgent` (the coordinator) **plans the search**:
  1. Reads the confirmed request.
  2. Calls `find_facilities` and `rank_facilities`.
  3. Calls `place_calls_batch`.
  4. Calls `wait_for_results`.
  5. Decides whether to widen the radius.
  6. Summarises for the coordinator, then `request_hold` and `notify_requester` when asked.
- **Code still guards what must never go wrong:**
  - `place_calls_batch` and `request_hold` dial only through `can_dial()`.
  - `notify_requester` sends only through `can_message()`.
  - Batch size, max calls per request and test-mode routing are enforced in the tools, not the prompt.
- **Two runtimes, chosen by `AGENT_RUNTIME`:**
  - `local`: ADK's runner inside the back-end process. Used for building and tests, and as the fallback.
  - `agent_engine`: the same agent deployed to **Vertex AI Agent Engine** (Gemini Enterprise Agent Platform). Its tools are thin HTTP clients that call the back end's `/agent-api/*` endpoints over HTTPS with a separate `AGENT_API_TOKEN`, so the guards (`can_dial`, `can_message`, the approvals) stay in the back end.
  - Either way, tool calls are streamed to the console as `agent.step` events.
- **The Gemini Enterprise app** (registering the agent there) is roadmap. Pay-as-you-go needs purchased prepaid credits, and pay-as-you-go licences may not cover custom agents (checked 4 Dec).

## 6. Data (Firestore)
Collections, following design §8:
- `facilities`
- `requests`
- `calls`, with the transcript lines and the outcome
- `events`, the stream the console replays
- `availability`
- `audit_log`

Notes:
- The back end owns every write; the worker reaches data only through the back end (AgentHire layer rule).
- The live event bus stays in the back-end process for the SSE push. Every event is also written to Firestore, so the console can replay with `Last-Event-ID` (SevaMitra pattern).
- **Geo queries:** about 150 facilities across the three districts, so a haversine filter in memory. Store `geohash` anyway so it can scale later.
- **Facility data:** live from e-RaktKosh (directory and stock), plus Google Places for location and current phone numbers. Not a static CSV. See `DATA_SOURCES.md`.

### Memory (no Mem0 / Hindsight)
| Kind | What | Where |
|---|---|---|
| In-call (working) | What has been said, the facts recorded, the language, the required facts still missing | Engine call state (AgentHire `voice/engine/state.py`). The whole transcript fits in context, since a call is at most 3 minutes |
| Per request (short-term) | The request, its calls, outcomes, ranking and hold | ADK session state plus Firestore `requests` / `calls` |
| Long-term | Per-facility notes: the language that worked, "ask for the blood bank extension", no-answer count, do-not-call, and the last *confirmed* availability with its expiry | Firestore `facilities` / `availability`. **Only code writes them, from verified outcomes.** Notes go into the next call's opening prompt. Availability is used for ranking and never shown as an answer |

Why not a general memory layer: grounding (no fact may come from anywhere but this call's transcript), the minimal-patient-data rule, latency inside a voice turn, and the setup time. ADK's memory service backed by Vertex AI Memory Bank *(verify status)* is a stretch goal, for procedural notes only.

## 7. App
- **Back end:** FastAPI on Python 3.12, ported from AgentHire:
  - settings
  - models
  - events
  - calls/dialler
  - guardrails and `text_match`, plus number words
  - writers on Gemini
  - SQLite → Firestore
  - the one-call-at-a-time calling step rewritten for parallel calls
- **Web:** the AgentHire web app re-skinned into the coordinator console:
  - request with chips and read-back
  - 6 live call tiles with transcripts and Listen live
  - ranked results with quotes and "not confirmed" badges
  - Leaflet map, using AgentHire's existing tiles (no key)
  - hold and SMS preview
- **Hosting:**
  - One `e2-standard-4` VM (or similar) in `asia-south1`, Ubuntu.
  - Caddy for HTTPS on `<ip>.sslip.io` (the microphone needs HTTPS).
  - systemd units for the back end and worker; the worker restarts automatically.
  - `AGENT_NAME=lifecall-cloud` on the server, so laptop and server workers never take each other's calls.
  - Details in `DEPLOYMENT.md`.

## 8. Python packages (starting pins; check versions at setup)
- `livekit-agents[google,silero,turn-detector,sarvam]~=1.8`
- `livekit-plugins-noise-cancellation`
- `livekit-api`
- `google-genai`
- `google-adk`
- `google-cloud-firestore`
- `google-cloud-speech` and `google-cloud-texttospeech`, if the LiveKit Google plugin does not cover Chirp 3 / transcribe-live **(verify)**
- `fastapi`, `uvicorn[standard]`, `pydantic`, `httpx`, `python-dotenv`, `pyyaml`
- `twilio`
- `pytest`

## 9. Accounts and keys (names only; values in `.env`, never committed)
| Service | Variables |
|---|---|
| Google Cloud | `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_APPLICATION_CREDENTIALS` (service-account file on the laptop; the VM uses its attached service account) |
| Models | `LLM_MODEL_CONVERSATION`, `LLM_MODEL_WRITER`, `LLM_MODEL_ORCHESTRATOR`, `LIVE_MODEL`, `STT_PROVIDER` (`google_transcribe_live`/`chirp3`/`sarvam`), `TTS_PROVIDER` (`chirp3_hd`/`sarvam`), `VOICE_MODE` (`cascade`/`live`) |
| Sarvam (backup) | `SARVAM_API_KEY` |
| LiveKit | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_SIP_OUTBOUND_TRUNK_ID`, `AGENT_NAME` |
| Twilio | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `TWILIO_EDGE=singapore` |
| Safety | `TEST_MODE=true`, `ALLOWED_NUMBERS`, `DEMO_ROUTE_PHONE`, `TEST_MODE_PIN`, `INTERNAL_API_TOKEN` |

## 10. Open items to verify on Day 1
1. LiveKit Cloud plan limits: concurrent agent sessions (needs about 11) and concurrent SIP calls.
2. Whether the Twilio trunk and the LiveKit trunks still exist and work (`setup_phone.py --check`).
3. Which Vertex regions serve `gemini-3.8-live`, `gemini-3.8-flash`, `gemini-3.5-transcribe-live`, Chirp 3 STT and Chirp 3 HD.
4. Whether `livekit-plugins-google` can run `gemini-3.5-transcribe-live` / Chirp 3 as streaming STT, and Chirp 3 HD as TTS, in te-IN/hi-IN.
5. ~~Whether the credit covers Vertex AI and Agent Engine.~~ Checked 4 Dec: the hackathon credit (₹9,244, until 1 Jan 2027) and a welcome credit (₹28,569, until 20 Feb 2027) are on the billing account. Both are for "certain usage"; Vertex AI usage is expected to be covered. Confirm in Billing → Reports after the first day of use.
6. The status of Gemini 4 Hydrogen (GA or preview) on Vertex.

## Sources (checked 2 Dec 2026)
- [Gemini Live API overview (Agent Platform)](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api)
- [Live API: configure language and voice](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice)
- [Live API capabilities (Gemini API)](https://ai.google.dev/gemini-api/docs/live-api/capabilities)
- [Gemini 3.5 Transcribe](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-transcribe)
- [Chirp 3 transcription](https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3)
- [Chirp 3 HD voices](https://docs.cloud.google.com/text-to-speech/docs/chirp3-hd)
- [Function calling reference (Vertex)](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/model-reference/function-calling)
- [LiveKit Gemini Live plugin](https://docs.livekit.io/agents/models/realtime/plugins/gemini.md)
- [livekit-plugins-google on PyPI](https://pypi.org/project/livekit-plugins-google)
