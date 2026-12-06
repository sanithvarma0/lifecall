# LifeCall

**Build with Google Gemini** hackathon, PS 04 (Open Innovation: Real-World Voice AI). Team *E Nagaraniki Em Aindi*.

**Try it:** https://34-100-238-185.sslip.io (no sign-in; test mode). Simulated blood banks by default; judges can pick "Ring my phone" or "Real blood banks" in the **Who answers** pop-up (see [Safety first](#safety-first-test-mode)).

## The problem
In an emergency in India, a family that needs blood still has to phone one blood bank after another. The national stock portal (e-RaktKosh) is often hours out of date, so the only reliable answer is a phone call, made while the family is also trying to look after the patient.

## What LifeCall does
1. **You tell LifeCall what you need**, by voice, in Telugu, Hindi or English. It talks with you (Gemini Live), asks only for what is missing (group with +/−, the kind of blood the doctor wrote, units), stays in your language, and reads the request back. You can also type it ("B positive 3 units PRBC kavali, Kukatpally daggara"). Nothing is called until you tap Confirm.
2. **It finds licensed blood centres nearby** from the government's e-RaktKosh directory and ranks them, using portal stock only as a hint.
3. **It phones several at the same time** with Gemini Live, in Telugu, Hindi or English, following the language the blood bank speaks. Each call asks: is it available, how many units, and what must the family bring.
4. **It keeps only what it can prove.** After each call, every fact must quote the blood bank's own words from the transcript, and code checks the quote and the numbers. Anything else is shown as "not confirmed".
5. **You approve a hold**, and it calls the best centre back to ask them to keep the units aside, then sends the family an SMS with the address, a map link and the documents to bring.

The console shows it all live: the map, each call's transcript as it happens, the verified answers with their quotes, and the hold.

## Safety first: test mode
**By default the site calls no real blood bank or hospital.**
- Every call is answered by a **simulated blood bank**: a second Gemini Live agent playing a blood-bank desk. Each answer is labelled "simulated".
- In the builder's own tests, a real call rings only the builder's phone, labelled "answered by builder (test mode)".
- **For judges** (the link is shared only with them), the "Who answers" pop-up offers two live tests:
  - **Ring my phone**: the judge's own Indian mobile rings as the top-ranked blood bank, and the judge plays the staff. The rest are simulated. At most 5 a day per number and 15 in all.
  - **Real blood banks**: up to 3 licensed centres near the search point are phoned live. LifeCall says it is an AI with an enquiry, never claims a patient is waiting, never asks them to keep blood aside, and stops at once if they decline. If they ask not to be called again, they never are. At most 3 ring at once and 8 requests a day; no hold call in this mode.
- The site sends no SMS to visitors (see [Safeguards](#safeguards)).

## Architecture
```mermaid
flowchart LR
  U[Family / coordinator<br/>browser] -->|HTTPS, live events SSE| C[Caddy on a<br/>Compute Engine VM]
  C --> API[FastAPI API]
  API --> I[Voice intake: Gemini 3.8 Live<br/>typed intake: Gemini 3.8 Flash<br/>structured output]
  API --> A[ADK coordinator agent<br/>Gemini 3.8 Flash]
  A -->|tools| T[find, rank, place_calls_batch,<br/>wait_for_results, request_hold,<br/>notify_requester]
  T -->|can_dial| LK[LiveKit Cloud rooms]
  LK --> W[Caller worker<br/>Gemini 3.8 Live]
  LK --> S[Simulated blood bank worker<br/>Gemini 3.8 Live]
  LK -. builder or judge phone, or a real blood bank in judge mode .-> TW[Twilio SIP] -.-> PH[Phone]
  W -->|transcript| V[Verifier<br/>Gemini 3.8 Flash + code checks]
  V --> FS[(Firestore)]
  T -->|can_message| SMS[Twilio SMS<br/>preview on the public site]
  API --> FS
  ER[e-RaktKosh directory and stock] --> FS
  GP[Google Places] --> T
```
- **One VM** (`e2-standard-4`, Mumbai) runs the API, both LiveKit workers and Caddy. The workers hold long-lived audio sessions, so a VM fits them better than Cloud Run.
- **The call engine is data-driven.** Each call type (availability, hold) is written in [`voice/kinds.yaml`](voice/kinds.yaml) as requirements, not scripted lines: Gemini writes every sentence in the call's language. Per-language style files set an everyday register.
- **The model decides; code guards** what must never go wrong: who may be dialled (`can_dial`), who may be texted (`can_message`), that every fact quotes a real transcript line, and that a call cannot end before its answer is known.
- **Live events** (call lines, facts, outcomes, agent steps) go through Firestore to the console over Server-Sent Events.

## How Gemini is used
| Where | Model | What it does |
|---|---|---|
| Phone calls | Gemini 3.8 Live (native audio) | Speaks and listens on each call in Telugu, Hindi or English; records facts with tools while it talks; handles interruptions |
| Simulated blood banks | Gemini 3.8 Live | Plays a blood-bank desk with a set behaviour (has stock, none today, short answers, agrees to a hold…) |
| Request intake (voice) | Gemini 3.8 Live | A conversation with the requester: asks for what is missing, saves each detail with a tool (code checks the values), keeps their language, reads the request back |
| Request intake (typed) | Gemini 3.8 Flash, structured output | Typed request → group, component, units, place |
| Coordinator | Gemini 3.8 Flash via **ADK** | Plans the search, calls the tools, writes the ranked summary (its numbers are checked in code) |
| Verifier | Gemini 3.8 Flash, structured output | Transcript → outcome and facts, each with the quote and line it came from; code then confirms or rejects each one |
| Evals | Gemini 3.8 Flash | Plays the blood bank in text-mode regression calls, and judges each transcript |

All models run on **Vertex AI** (Gemini Enterprise Agent Platform). Other Google services: **Firestore**, **Compute Engine**, **Secret Manager**, **Cloud Logging**, **Google Maps Places API**.

## Where the data comes from
| Layer | Source | Used for |
|---|---|---|
| Who may be called | **e-RaktKosh blood centre directory** (Ministry of Health and Family Welfare, built by C-DAC), refreshed into Firestore | The dial allow-list: 157 licensed, active centres in Hyderabad, Rangareddy and Medchal-Malkajgiri |
| Who to call first | **e-RaktKosh stock**, fetched per request | A ranking hint only, shown with its age; never shown as an answer |
| Where they are, how to reach them | **Google Places** | Location, and current phone numbers fetched when a call batch is built |
| The answer | **LifeCall's own verified calls** | What the console shows, each fact with its quote |

The older Govt. Blood Bank Directory on data.gov.in was not used: its record is dated 2017. Details: [`build/DATA_SOURCES.md`](build/DATA_SOURCES.md).

## What is real, simulated and reused
| Part | Status |
|---|---|
| Blood-centre list and stock hints | **Real**, live from e-RaktKosh |
| Calls on the public site | **Simulated** blood banks (Gemini Live), labelled, unless a judge picks a live test |
| "Ring my phone" (judges) | **Real** phone call over Twilio to the judge's own mobile; the judge plays the blood bank; labelled "Your phone (judge test)" |
| "Real blood banks" (judges) | **Real** calls to up to 3 licensed centres, as an AI's enquiry with no patient claimed; labelled "Real blood bank, called live" |
| Calls in the builder's tests | **Real** phone calls over Twilio, to the builder's own phone |
| Verification, ranking, hold, SMS text | **Real** code, the same for simulated and real calls |
| SMS | Built for real; **preview only** on the public site (one real test SMS was delivered on 5 Dec) |

### What came from earlier work
LifeCall reuses parts of two earlier projects by the same builder. The problem, call types, data pipeline, parallel calling, coordinator agent, simulated blood banks, verifier, hold flow and console are new for LifeCall.

| From | What | Where in LifeCall |
|---|---|---|
| **AgentHire** (Builders 2026, 21–22 Nov 2026) | The data-driven conversation engine: call-type loader, call state, live tools, prompt builder, speech-text helpers, opening check | `voice/engine/` |
| AgentHire | Telugu and Hindi style guides | `voice/style/` (adapted) |
| AgentHire | The voice worker: room joining, waiting for the phone to be answered, turn handling | `voice/worker.py` (adapted; Gemini Live replaces the earlier speech pipeline) |
| AgentHire | Text mode, so evals run the same conversation code as calls | `voice/text_mode.py` (adapted to Gemini) |
| AgentHire | Quote matching for grounding | `backend/text_match.py` (number words for te/hi/en added) |
| AgentHire | Dial guard, event stream, API shell, settings, typed models | `backend/guardrails.py`, `backend/events.py`, `backend/main.py`, `backend/settings.py`, `backend/models.py` (all adapted) |
| AgentHire | Console store and live map | `web/src/store.ts`, `web/src/components/LiveMap.tsx` (adapted) |
| **SevaMitra** (Paytm merchant voice agent) | Twilio + LiveKit SIP set-up script | `scripts/setup_phone.py` |
| **Thinking Orbs** by Yogesh (MIT, `@yogesharc/thinking-orbs` 0.1.2, thinkingorbs.com) | The animated orb showing what LifeCall is doing in the voice conversation | `web/src/vendor/thinking-orbs/` (copied unchanged, with its licence) |

### What changed from the submission
- **Hosting:** one Compute Engine VM instead of Cloud Run, because the voice workers hold long-lived sessions.
- **Coordinator:** the ADK agent runs inside the API process. Deploying it to Agent Engine was planned but cut for time.
- **Fan-out:** calls are placed in parallel inside the process, not through Pub/Sub. BigQuery analytics were not built.
- **Scope:** blood only, in Telugu, Hindi and English, with SMS (not WhatsApp). Tamil and ICU beds are on the roadmap.

## Safeguards
The console's **Safeguards** screen shows these rules with their live values, plus the latest audit-log decisions.

- **Test mode, PIN-locked.** With test mode off, every call is refused. By default a request places 0 real calls. The only exceptions are the judges' two live tests, each with site-wide daily caps in code: a judge's own Indian mobile (5 a day per number, 15 in all), or up to 3 real blood banks per request (at most 3 ringing at once, 8 requests a day), never with a hold call.
- **Dial allow-list.** Only licensed, active e-RaktKosh blood centres can be called; centres that asked not to be called are skipped. At most 8 calls per request, one per centre, retried once only after no answer or busy. Every dial and SMS decision, allowed or refused, is written to an audit log.
- **AI disclosure.** The caller is an AI assistant acting for the family. It never claims to be human, and when asked who it is, it says it is an AI assistant. It does not open the call by saying so: the builder's judgement is that a busy blood-bank desk is likely to hang up on a call that starts with "I am an AI", and in an emergency a lost call costs the family time. So it asks about the blood first and tells them it is an AI as soon as they ask. On a judge's **Real blood banks** test it is different: it opens by saying it is an AI assistant from LifeCall with an enquiry, never says or suggests that a patient is waiting (if asked, it says plainly that none is), never asks them to keep blood aside, and ends at once if they would rather not answer.
- **No price talk, no medical advice.** It never negotiates or asks about price (it only notes a charge they mention), and never suggests another blood group or component.
- **Grounded answers.** No fact appears without the blood bank's own words. Code checks each quote against the transcript line and each number or yes/no against those words, in all three languages. The portal's stock figure is never shown as an answer.
- **A hold is a request.** It is asked only after the coordinator approves it, only at a centre that confirmed the blood on a call, and it counts as held only if the centre's own words say so. The SMS lists the documents the centre asked for; the blood is issued through the centre's own process.
- **Consent and privacy.** Checking availability needs no patient details. The patient's name is shared on a hold call only if the family agreed (the API refuses it otherwise); the family's number only if they choose to share it. Phone numbers are masked in the console. In test mode SMS can go only to the builder's phone, at most 2 per request.
- **Data retention.** Call audio is never recorded. Transcripts and call records are deleted after 7 days; requests and the audit log after 30 days (Firestore TTL). Call-log files on the server are deleted after 7 days.

## Latency
Measured on real and simulated calls from the VM (5–6 Dec):
| What | Result |
|---|---|
| Agent's reply after the other side stops speaking | median **0.42 s** on test calls (4 Dec); 0.3–0.5 s on the real calls of 6 Dec |
| Hang-up after the goodbye | 1.5–2.0 s (was 14–15 s before the fix of 6 Dec) |
| Request confirmed → calls dialling | 14–27 s on the public runs of 6 Dec (finding, stock hints, ranking, the agent's steps) |
| Call ends → verified answer on screen | 3–9 s (was 53 s) |
| Request confirmed → first verified answer | **1:40–1:56** on the public site (was 3:26) |
| Parallel load | 5 simulated calls at once (10 Gemini Live sessions) all completed; at 5, one call's median reply rose to 4.9 s |

## Evals
- **Regression:** 14 scenarios, each one something that went wrong on a test call (a bad line, a joke first, a wrong number, teasing, an answer with no number, an offer of another blood group, hold agreed and refused…). Each replays as a text call through the same conversation code the phone calls use, against a Gemini blood bank, and Gemini judges the transcript against plain-language checks. Full run on 6 Dec: **13 of 14 passed**; the one miss (`bad_line`: asked to repeat, the agent reused its words instead of rephrasing) passed on both re-runs.
- **Tests:** 360 Python and 17 console tests, no network: the dial and SMS guards, the judge modes' caps, the verifier's quote and number checks in three languages, call-ending rules, the hold flow and the API.

## Unit economics
An **estimate** for one search with 6 real calls, 1 hold call and 1 SMS, from official list prices (6 Dec 2026) and call sizes measured on the VM (median call 48 s, 3 replies from the blood bank). Per-call usage logging is not built yet, so token counts are worked out from those sizes.

| Item | Basis | Per search |
|---|---|---|
| Phone minutes (7 calls) | Twilio, India mobile, $0.0496/min, about 1 min each | $0.35 |
| Gemini Live (7 calls) | $3.00/1M audio in, $12.00/1M audio out, $0.75/1M text in; the session context (a ~3.5k-token prompt plus the audio so far) is billed again each turn; 25 audio tokens per second (the rate the page gives for Gemini 2.0 Flash Live; assumed the same) | about $0.25–0.35 |
| Verifier (7 calls) | Gemini 3.8 Flash, $0.75/$3.75 per 1M tokens in/out (introductory until 31 Dec 2026) | about $0.06 |
| Coordinator and intake | Gemini 3.8 Flash, same prices | about $0.06 |
| SMS | Twilio India, $0.0832 per segment, 3 segments | $0.25 |
| **Total** | | **about $0.90–1.10** |

Not included: LiveKit (the prototype runs on the free plan), Google Places lookups, and the VM (about the same cost whether it runs one search or many). From 1 Jan 2027 Gemini 3.8 Flash doubles to $1.50/$7.50, adding about $0.12. The SMS is the largest single item; a shorter message (one segment) would save $0.17.

Sources: [Vertex AI generative AI pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing), [Twilio Voice pricing, India](https://www.twilio.com/en-us/voice/pricing/in), [Twilio SMS pricing, India](https://www.twilio.com/en-us/sms/pricing/in).

## Running it
Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20+ for the console. Copy `.env.example` to `.env` and fill in values (Google Cloud project, LiveKit, Twilio, Maps key). **Never commit `.env`.**
```powershell
uv sync
```
```powershell
npm --prefix web install
```
Tests (no network):
```powershell
uv run pytest
```
```powershell
npm --prefix web test
```
Run the pieces locally (each in its own terminal):
```powershell
uv run uvicorn backend.main:create_app --factory --port 8000
```
```powershell
uv run python -m voice.worker dev
```
```powershell
uv run python -m voice.facility_worker dev
```
```powershell
npm --prefix web run dev
```
Useful scripts:
```powershell
uv run python -m evals.regression
```
```powershell
uv run python -m evals.quick --language te --behaviour as_portal
```
```powershell
uv run python -m scripts.simulate_call --behaviour none_today --language hi
```
```powershell
uv run python -m scripts.refresh_directory
```
- `evals.regression`: every scenario that went wrong on a test call, replayed as a text call against a Gemini blood bank and judged by Gemini. Results go to `evals/last_regression.md`.
- `scripts.simulate_call`: one simulated phone call end to end through LiveKit (needs both workers).
- `scripts.run_request` (on the VM): a whole request from the command line; `--real 1` rings the builder's test phone.
- Deploying to the VM: [`build/DEPLOYMENT.md`](build/DEPLOYMENT.md).

Design docs are in [`build/`](build/) (start with [`build/PROGRESS.md`](build/PROGRESS.md) and [`build/DECISIONS.md`](build/DECISIONS.md)); the original idea and submission are in [`docs/`](docs/).

## Roadmap
- **Real blood centres, with their consent:** an opt-in list, a call window, and a do-not-call register the centres control
- **Tamil and more languages:** the engine is language-driven, so a language needs a style file, number words and evals
- **ICU beds** (ICU, ventilator, NICU, PICU), using hospital lists and Places, as designed
- Per-call cost and latency panel in the console, from logged usage
- The coordinator on Vertex AI Agent Engine, and WhatsApp alongside SMS
