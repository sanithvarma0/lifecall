# LifeCall: Build plan (Fri 4 – Sun 6 Dec 2026)

_Status: v1, agreed 4 Dec 2026. The builder is shortlisted (2 Dec) and the $100 credit is redeemed. The build window ends **Sun 6 Dec**, and the plan is to **submit by Sunday 20:00**, not at 23:59. The builder works solo, about 16 h a day: about 8 h left today, 16 h on Saturday and 12 h on Sunday (about 36 h). Claude Code writes modules alongside, while the builder tests calls._

## 1. Milestones (after each one there is something to show)
| # | Milestone | Done when | Target |
|---|---|---|---|
| M1 | **Text conversation + live data** | A `blood_bank_availability` conversation runs in text mode on Gemini in te/hi/en; Firestore holds about 150 e-RaktKosh facilities, geocoded | Fri, hour 4 |
| M2 | **One verified real call** | A call to the builder's phone in Telugu and in Hindi produces a transcript and a **verified** `CallOutcome`; voice set-up chosen (B or A1) | Fri, end |
| M3 | **6 parallel calls, agent-driven** | One request starts the ADK agent, which places 1 real and 5 simulated calls; outcomes are verified and ranked | Sat, hour 7 |
| M4 | **Console** | Request → live tiles → results with quotes → map, in the browser | Sat, hour 12 |
| M5 | **Hold + SMS** | Coordinator approves → hold call → verified → SMS arrives | Sat, end |
| M6 | **Deployed** | HTTPS on the VM, test mode on, smoke test passes twice, demo freeze | Sun, hour 5 |
| M7 | **Submitted** | Video, README, LinkedIn post, form submitted | Sun, hour 11 |

## 2. Hour-by-hour

### Friday 4 Dec (about 8 h)
| Hours | Block | Tasks | Ref |
|---|---|---|---|
| 0.5 | Accounts | Check the credit (Billing → Credits). Create the project, link billing, enable APIs, set the budget alert. Create Firestore with TTLs. **Read the hackathon Terms on code reuse** | DEPLOYMENT §1–3 |
| 1.0 | Repo skeleton | `git init` in `Gemini_Hack/`; private GitHub repo. Copy from AgentHire: `voice/engine/*`, `text_mode.py`, `worker.py`, style files, `calls.py`, `guardrails.py`, `text_match.py`, `events.py`, `mode.py`, `messages.py`, `settings.py`. From SevaMitra: `setup_phone.py`. Add `pyproject.toml`, `.env.example`, `config.yaml`. README section "What came from earlier work". No-network tests pass | LLD §1–2 |
| 1.5 | Gemini model layer | `backend/llm.py` (google-genai on Vertex: streamed text, function calling, structured output). `TextConversation._complete` → Gemini. `kinds.yaml` with `blood_bank_availability`. Text-mode run in te/hi/en with a Gemini text persona | LLD §6, §8 |
| 1.0 | Live data | `sources/eraktkosh.py` (directory + stock; fixtures from 2 and 4 Dec), `sources/places.py` (geocode), `jobs/refresh.py`, `store.py`. Load the about 150 facilities. **→ M1** | DATA_SOURCES §2 |
| 2.0 | Voice test, B vs A1 | `setup_phone.py --check`; Twilio India permissions. Worker with `VOICE_MODE=live` (Gemini 3.8 Live) and `VOICE_MODE=cascade` (Gemini transcription → Flash → Chirp 3 HD). `call_me.py` to the builder's phone: 2 calls per set-up (Telugu, Hindi), **one of each with background noise** (TV or crowd audio near the phone). Score: transcript accuracy → tool calls → latency → voice. Pick one and log it in DECISIONS | TECH_STACK §3 |
| 2.0 | Verifier | `verifier.py` (Gemini structured output → `CallOutcome`); grounding checks (the quote must be from the other side's line); number words te/hi/en; unit tests. Run it on the voice-test transcripts. **→ M2** | LLD §9 |

**Go/no-go (Friday night):** if both B and A1 give unusable Telugu transcripts, switch the caller's speech-to-text to Sarvam first thing on Saturday (1 h), and keep Gemini for the conversation and the personas.

### Saturday 5 Dec (about 16 h)
| Hours | Block | Tasks | Ref |
|---|---|---|---|
| 2.0 | Simulated blood banks | `persona.py` (6 behaviours); `voice/facility_worker.py` (Gemini Live persona with **hospital background noise** through LiveKit background audio); `calls.dispatch_facility()`. One simulated call end to end | LLD §5.3 |
| 2.5 | Parallel calls | `batch.py` (one task per call, states, stop rule, retry); `can_dial` limits; `facilities.find / rank / build_batch` with the Places contact refresh. 1 real + 5 simulated calls from a script. **Check LiveKit and Gemini Live concurrency here** | LLD §5.2, §7 |
| 2.0 | ADK agent + intake | `agent/coordinator.py` + 7 tools + `agent.step` events; `intake.py` (audio → `ParsedRequest`). **→ M3** | LLD §6 |
| 1.0 | API + SSE | Endpoints (LLD §10); events in Firestore; SSE replay | LLD §10 |
| 4.0 | Console | Request screen (record, chips, read-back, language pick, confirm); call tiles (status, transcript, labels, Listen live); results (facts + quotes, "not confirmed", grey portal hint); Leaflet map; KPIs. **→ M4** | HLD §4 |
| 2.0 | Hold + SMS | `hold_request` call type; `POST /hold` approval; `request_hold`, `notify_requester`, `can_message`; hand-off screen with an SMS preview. **→ M5** | LLD §6, §8 |
| 1.5 | Cost and latency | **Cost-per-search panel:** usage events (call minutes per leg, Gemini tokens, Live audio minutes, STT/TTS, SMS) × prices in `config.yaml`. **Per-turn latency** (median and p90 per call) in the console | ARCHITECTURE §3, §7 |
| 1.0 | Evals | `evals/scenarios.yaml`: 6 behaviours × te/hi/en; fix failures (no price talk, never claims to be human, says it's an AI when asked, facts verified) | LLD §12 |

**Go/no-go (Saturday hour 8):** if M3 isn't reached, let the tools run in a fixed order. The ADK agent then writes only the summary and the hold step, and that change is logged in DECISIONS.

### Sunday 6 Dec (about 12 h)
| Hours | Block | Tasks | Ref |
|---|---|---|---|
| 2.5 | Deploy | VM, secrets, Caddy, systemd, Ops Agent, seed data, `deploy.ps1` | DEPLOYMENT §4–10 |
|  | Order note | Agent Engine comes right after the smoke tests, so a working VM demo exists before it's tried | |
| 1.5 | Smoke tests | Smoke test ×2 on the VM; fix | DEPLOYMENT §11 |
| 1.5 | Agent Engine | Deploy the ADK coordinator to **Vertex AI Agent Engine** (Gemini Enterprise Agent Platform), with tools calling the back end's internal API. Set `AGENT_RUNTIME=agent_engine`; the in-process runner stays as the fallback (`AGENT_RUNTIME=local`). Rerun one smoke-test request. **If it isn't working within 1.5 h, keep the local runner** and list Agent Engine as roadmap | DEPLOYMENT §14 |
| 1.0 | Safeguards | A **Safeguards** screen in the console and a README section covering:<br/>• consent: SMS and patient name only with consent<br/>• AI disclosure (never claims to be human; says it's an AI when asked)<br/>• test mode<br/>• the dial allow-list<br/>• a hold is a request: confirmed only from the blood bank's own words, and the SMS says so<br/>• data retention | HLD §8, ARCHITECTURE §4 |
| 1.0 | Rehearse + freeze | 3 full rehearsals; `demo-final` tag; disk snapshot. **→ M6** | DEPLOYMENT §10.3 |
| 2.0 | Video | Record and edit the 1–2 min video with English subtitles (shot list in `DEMO.md`) | DEMO.md |
| 1.5 | README + LinkedIn | README covering:<br/>• problem<br/>• architecture diagram<br/>• Gemini usage<br/>• data sources<br/>• how to run<br/>• reused, simulated and real parts<br/>• safeguards<br/>• unit economics<br/>• latency results<br/>• roadmap (Tamil, real facilities with consent, ICU)<br/><br/>Then post on LinkedIn | docs/05 §5 |
| 1.0 | Submit | Fill in the form: URL, repo link, video, post; **submit by 20:00**. **→ M7** | docs/05 §6 |
| 0 | Buffer | Used by the Agent Engine block. The cut list now starts with Agent Engine (keep the local runner) | |

## 3. Cut list (when behind, cut in this order)
1. Agent Engine deployment (keep the in-process ADK runner)
2. Eka API test (stay on e-RaktKosh stock)
3. Listen live
4. Background noise in personas (keep the real-call noise test from Friday)
5. Cost panel in the console (keep the cost table in the README)
6. The no-answer retry
7. Batch size 6 → 4
8. The hold **call** (keep the approval and the SMS, labelled "hold not yet confirmed")

**Never cut:**
- test mode
- `can_dial` / `can_message`
- the verifier's quote checks
- simulated / test-mode labels
- the video and the submission

## 4. Judges' feedback (2 Dec), and the response
| They asked | We do |
|---|---|
| Low-latency turn-taking on noisy hospital lines | Friday noise test on real calls; personas play hospital noise; the console shows per-turn latency (median and p90); README reports the numbers |
| Hindi, Telugu **and Tamil** | Telugu, Hindi and English in the prototype. **Tamil is roadmap** (the engine is language-driven, so it needs a style file, number words and evals); the README says so |
| Consent, AI disclosure and hold-confirmation safeguards | The Safeguards screen and README section. AI disclosure: the agent **never claims to be human and says it is an AI when asked** (builder's choice, reasons given in the README) |
| Per-search telephony and inference unit economics | The cost-per-search panel from real usage, plus a README table at prototype and at scale |

## 5. Risks to watch during the build
| Risk | Watch at | Plan B |
|---|---|---|
| Telugu transcript quality | Friday voice test | Sarvam STT for the caller |
| LiveKit / Gemini Live concurrency < 11 sessions | Saturday, parallel calls | Batch of 4 |
| A second agent can't be dispatched into the room | Saturday, simulated calls | A persona bot participant (SevaMitra spike pattern) |
| e-RaktKosh endpoint changes | Any time | Last good copy in Firestore; Eka |
| Region latency (models served only from the US) | Friday voice test | Accept it, or try `global`; report it honestly |
| Running out of time | Each go/no-go | The cut list |
