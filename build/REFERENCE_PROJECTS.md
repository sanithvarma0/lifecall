# LifeCall: what we take from the two earlier voice projects

_Read on 2 Dec 2026. Paths are relative to `C:\Users\WTSL_HYD\Downloads\SAN_PREP\`._

| Project | Folder | What it is | Role for LifeCall |
|---|---|---|---|
| **AgentHire** | `Equal_Hack/` | Finds providers, phones them in Telugu/Hindi, grounded shortlist (Builders 2026, 21–22 Nov) | **Main base**: engine, worker, dialler, guardrails, writers, web, evals, deploy |
| **SevaMitra** | `sevamitra-main/` | Paytm merchant service agent (LangGraph + mock Paytm + LiveKit/Sarvam) | **Telephony setup and patterns**: Twilio/LiveKit SIP bootstrap, SSE replay, gate pattern, voice lessons |

## 1. AgentHire: the shape LifeCall inherits
- **Processes:** FastAPI back end (port 8000, SQLite, SSE) · LiveKit voice worker (`python -m voice.worker dev`) · React/Vite web (5173).
- **Layer rules:**
  - The back end decides; the worker only converses.
  - Only the back end dials (`backend/calls.py` `place_call` → `can_dial`).
  - The worker reports every event to `POST /events`.
  - The web app never touches the DB.
- **The worker has no model.** In LiveKit's `AgentSession`, STT, VAD and TTS are set but there is no LLM. Each final transcript goes to `TextConversation.reply()` (`voice/text_mode.py`), the same code that text mode and the evals run. The reply streams to TTS as clauses and sentences (`voice/worker.py:137-181`).
  - This is a **cascaded** pipeline (STT → text model → TTS), not speech-to-speech.
- **Engine (`voice/engine/`):**
  - Requirements-driven kinds in `voice/kinds.yaml`.
  - Style files in `voice/style/{te,hi}.yaml`.
  - Live state in `state.py`, which handles language switching (3+ words in the new script).
  - Four tools in `tools.py`: `record_fact` (refused unless the quote was said), `set_outcome`, `mark_do_not_call`, `end_conversation` (refused without an outcome or while required facts are missing).
  - Speech cleaning, and an opening check before the first line is spoken.
  - A test fails if the engine hard-codes trades, places or Indian-script sentences.
- **After the call:**
  - `backend/writers/call_result.py`: a larger model writes the result from the whole transcript, with a quote and line number per fact.
  - `backend/guardrails.py` `ground_call_result` checks it with `backend/text_match.py`: at least 60% word overlap, an exact match for quotes of 3 words or fewer, and Devanagari and Telugu ranges.
  - **Number words are not handled yet** (digits only). LifeCall must add them.
- **Dialler (`LiveKitDialler.dial`):**
  1. Create the room.
  2. Dispatch the agent.
  3. **Wait until the agent has joined** (otherwise the person picks up to silence).
  4. `create_sip_participant`.

  The worker waits for `sip.callStatus == active`, prepares the opening while the phone rings, and waits 1 s before speaking.
- **`can_dial`:**
  - Test mode routes every call to `DEMO_ROUTE_PHONE`, which must be in `ALLOWED_NUMBERS`.
  - The number must be approved for the job.
  - Calling hours apply, except for the builder's own numbers.
  - Do-not-call is respected.
  - Max calls per job.
  - A rerouted call is marked `routed_to` and is never shown as the provider's own answer.
- **Other pieces worth keeping:**
  - The PIN-locked test-mode switch (`backend/mode.py`).
  - Listen live with a hidden listen-only token (`components/ListenLive.tsx`).
  - The Leaflet night map (`components/NightMap.tsx`).
  - The evals: a model plays the provider (`evals/run.py`, `scenarios.yaml`).
  - The deploy: one VM + Caddy (HTTPS on `<ip>.sslip.io`) + systemd. The worker auto-restarts, and `AGENT_NAME` is separate for the server.
- **The OpenAI coupling is small:**
  - `TextConversation._complete` (Responses API, streamed, with tools).
  - The writers (`backend/writers/*`).
  - About 17 references in total.

  Swapping in Gemini (google-genai) is a contained change.
- **Settings:** `config.yaml` holds the product rules (call cap 180 s, wrap-up at 150 s, turn-taking, voices). `.env` holds the secrets. Only `backend/settings.py` reads either.
- **What it does NOT do:**
  - **Parallel calls.** HLD decision 6 is "one call at a time" (`backend/jobs/calling.py`), so LifeCall rewrites this step.
  - Simulated callees over voice. Evals simulate the other side in text only.

## 2. SevaMitra: what it adds
- **`scripts/setup_phone.py`:** an idempotent Twilio + LiveKit SIP bootstrap with `--check`. It:
  - creates the US number and the Elastic SIP trunk;
  - adds credentials;
  - rewrites to the **Singapore edge**;
  - recreates the LiveKit outbound trunk so the credentials match;
  - adds an inbound trunk and a dispatch rule;
  - writes `LIVEKIT_SIP_OUTBOUND_TRUNK_ID` back to `.env`.

  AgentHire reused the same trunk. Check it still exists before re-running.
- **Dial pattern:** `create_sip_participant(wait_until_answered=True)` inside `asyncio.wait_for`; on failure the call becomes MISSED and the room is closed. For parallel calls: one room per call, each dial in its own task, and a strong-reference task set (`backend/platform_svc/calls.py:19-26`).
- **Stub/real LiveKit client** switched on `LIVEKIT_URL`, so tests never need LiveKit (`livekit_client.py`).
- **SSE:**
  - DB-backed replay via `Last-Event-ID` / `?after=`.
  - 15 s heartbeat and `X-Accel-Buffering: no`.
  - A polling fallback for Cloudflare quick tunnels, which break SSE.
- **Gate pattern** (`agent/gate.py`): a pure `check() -> Decision(allow|block|escalate)` before each tool call, with the block message fed back to the model. Also `agent/checks.py`: every number spoken must come from tool facts.
- **Voice spike** (`spikes/spike_a_voice.py`): a bot participant pushes TTS audio into a room and records the agent. This is the seed for **simulated blood banks over voice**.

## 3. Lessons from real calls (both projects)
| Lesson | Source |
|---|---|
| A speech-to-speech model (`gpt-realtime-2.1`) answered faster (0.6 s vs 1.8 s) but **its transcript of Telugu was unreliable** ("Hola", Chinese characters, garbled). Grounding depends on the transcript, so the cascaded Sarvam pipeline was chosen. | AgentHire Test 3 |
| Sarvam STT auto-detect wrote Hindi in the wrong scripts, so STT is fixed to the call's starting language. | AgentHire config |
| Twilio's default edge routed India calls via the US and audio broke up. Use the Singapore edge. | SevaMitra |
| LiveKit's cloud interruption model hit a rate limit (45/min). Use local VAD interruption. | SevaMitra |
| TLS setup and heavy imports stalled the event loop and cut words. Prewarm them. | SevaMitra |
| Ring the phone only after the agent joins. Prepare the opening while it rings, then wait 1 s before speaking. | Both |
| Phone end-of-turn max delay: 1.5 s (3.5 s made 7 of 17 turns wait about 2.9 s). | AgentHire |
| End-to-end turn latency: about 1.3 to 3.2 s (SevaMitra), and 2.4 to 7.3 s before tuning (AgentHire). | Both |
| Small models (`gpt-4.1-mini`, `gpt-4o-mini`) skipped tool calls on Hindi/Telugu input. Test tool-calling in te/hi before choosing the Gemini model. | SevaMitra |
| A twilio US number shows as +1 caller ID on Indian phones. SMS to Indian mobiles arrived within 6 s. | AgentHire Test 2 |
| The live agent took "available = yes" from a greeting. The post-call writer over the full transcript fixed it. | AgentHire |
