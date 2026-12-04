# AgentHire: reference (my earlier hackathon project, the base engine for LifeCall)

Source: AgentHire `README.md` shared on 1 Dec 2026.

## What it is
**"A voice assistant that hires people for you, from an electrician to an engineer."** You say who you need; it finds real people, phones them in their own language, and brings back a shortlist with their own words as proof. You decide; it books.

- Built **solo** at **Builders 2026 (OpenAI x Equal AI), Hyderabad, 21–22 Nov 2026**, Build Creative track
- Live demo: https://3-213-208-226.sslip.io (test mode: every call rings the builder)
- Code: https://github.com/sanithvarma0/agenthire
- Docs in repo: `AGENTS.md` (run it), `docs/SUBMISSION.md` (evidence; what is built, reused, simulated), `docs/SCOPE.md`, `docs/TECH_STACK.md`, `docs/HLD.md`, `docs/LLD.md`, `docs/BUILD_PLAN.md`
- Earlier reference project: **SevaMitra** (a voice service agent on the same stack). It informed the phone setup (Twilio trunk, LiveKit SIP trunks and dispatch), worker structure, turn-taking settings and the browser event-stream client. The organisers confirmed that copying from one's own earlier work was allowed.

## Flows
**At home ("my kitchen tap is leaking"):**
1. **Brief:** talk in Telugu/Hindi/English (or a mix); a real-time avatar asks what a plumber would need to know; reads back a one-line summary for OK.
2. **Find:** real plumbers near the location from **Google Places**, ranked by distance, rating and reviews, on a night map.
3. **Call:** one tap; phones the top two, one at a time, in everyday Telugu or Hindi ("like a neighbour calling"); asks when they can come and what they charge; live transcript; **Listen live**.
4. **Compare:** who can come, when, for how much, each quoted from the call, with one recommendation.
5. **Book:** calls back to confirm the time and texts them the address.

**At work ("we need a data engineer"):**
1. **Role brief:** HR describes the role; the assistant writes the JD, five screening questions and a scoring guide; HR approves.
2. **Candidates:** crawls the web for public profiles (never takes phones/emails).
3. **Screen:** up to 3 candidates; an English screening call of up to 5 min (Hindi/Telugu mixed in understood); in the demo the call rings the builder, labelled as such.
4. **Shortlist:** each answer scored 1–5 against the guide; shown only if the candidate's own words behind it are in the transcript; content only (never accent, fluency or grammar).

## Why it is "AI-native" (patterns to keep in LifeCall)
- **One conversation engine, driven by data:** every conversation is an entry in `voice/kinds.yaml`, written as **requirements, not scripted sentences**; the model writes every line in the call's language. A test fails if the engine or kinds file names a trade or place, or contains scripted Hindi/Telugu.
- **The model decides; code guards.** Code enforces only what must never go wrong:
  - who may be dialled: `can_dial` (approval, calling hours, do-not-call, 3 calls per job)
  - that a fact quotes the person's own words
  - that a call can't end before its outcome is known
- **Grounded results:** after each call a larger-model writer reads the transcript; code confirms every fact against the exact line it cites and any number against the number said; failures show as "not confirmed".
- **Indian languages first:** Sarvam STT in code-mixed mode + Sarvam voices; per-language style files for everyday register; calls follow language switches (Telugu ↔ Hindi).

## Safety by default
- **Test mode** is on unless switched off: providers are found for real, but every call/SMS goes to `DEMO_ROUTE_PHONE`, labelled "answered by you".
- Test-mode switch locked unless `TEST_MODE_PIN` is set; locks for 10 min after 5 wrong PINs; the submission zip has no PIN, so copies stay in test mode.
- Only `place_call` dials (through `can_dial`); only `backend/messages.py` sends messages (through `can_message`).
- Nothing is dialled without the user's tap; nobody found by the web crawl is ever contacted.
- Never claims to be human; if sincerely asked, says it is an AI.

## Stack
| Part | Choice |
|---|---|
| Voice | LiveKit Agents 1.8 worker, Twilio SIP for real phone calls, Sarvam STT (`saaras:v4`, code-mixed) and TTS (`bulbul`), noise cancellation |
| Models | OpenAI `gpt-5.5` (Responses API, streamed, reasoning low) for conversations, brief, posting, result, comparison and scoring writers; web search tool for the candidate crawl |
| Avatar | Synthesia real-time avatar (LiveKit plugin), lip-synced to the Sarvam voice; orb fallback |
| Back end | FastAPI, SQLite, event bus streamed to the browser over SSE |
| Web | React 19, Vite, TypeScript, zustand, Leaflet night map, `livekit-client` |
| Places | Google Places Text Search + reverse geocoding from browser location |
| Deploy | AWS c7i.xlarge (us-east-1), Ubuntu 24.04, Caddy (HTTPS on `<ip>.sslip.io`), systemd services; worker auto-restarts if LiveKit drops; `AGENT_NAME=agenthire-cloud` so laptop and server workers don't take each other's calls |

```text
browser ──HTTPS──▶ Caddy ──▶ FastAPI back end ──▶ SQLite, event bus (SSE back to the browser)
   │                              │  place_call / open_room
   └──WebRTC──▶ LiveKit Cloud ◀───┘
                    │ dispatches
                    ▼
             voice worker (LiveKit Agents) ──▶ Sarvam STT/TTS, OpenAI, Synthesia avatar
                    │ Twilio SIP
                    ▼
                 a real phone
```
The worker holds no model of its own: every turn goes through the same `TextConversation` the evals use, so the text evals test exactly what runs on a call.

## Repo map
| Path | Contents |
|---|---|
| `backend/` | FastAPI app: jobs and their steps (`jobs/`), finders, writers, guardrails, calls, messages |
| `voice/` | Conversation engine (`engine/`, no LiveKit code), the LiveKit worker, text mode, kinds and style files |
| `web/` | React app, one screen per step in `src/screens/` |
| `evals/` | Scenario runner and scenarios |
| `deploy/` | Server provisioning and deployment |
| `docs/` | Scope, tech stack, HLD, LLD, build plan + progress log |

## Running it
```bash
cp .env.example .env    # fill keys: OpenAI, Sarvam, LiveKit Cloud (+ Twilio SIP trunk), Twilio, Google Maps, Synthesia
bash scripts/setup.sh   # installs everything (Python 3.12 via uv), starts back end, worker and web on http://localhost:5173
```
Manual: `uv venv --python 3.12 && uv pip install -r pyproject.toml` · `npm --prefix web install` · `python -m uvicorn backend.main:create_app --factory --port 8000` · `python -m voice.worker dev` · `npm --prefix web run dev`. Keep `TEST_MODE=true`; set `ALLOWED_NUMBERS` and `DEMO_ROUTE_PHONE` to your own phone.
Tests (no network): `python -m pytest`, `npm --prefix web test`.
**Evals:** `python -m evals.run`. A model plays the tradesperson or candidate; 12 scenarios (available, busy, voicemail, Hindi reply to a Telugu call, wrong number, booking, voice brief, screening interested/not interested); results in `evals/last_run.md`.
Text mode: `python -m voice.text_mode --language te --calling "<shop name>" --work "..." --area "<colony, locality>"`.

## "What's next" in the README
WhatsApp and voice notes as the way in; memory of providers ("call the same plumber as last time"); more sources (JustDial, Urban Company) and consented job-board applicants.

## Why not resubmit AgentHire as it is
1. It may break the rules on entering the same project in two hackathons (check the Terms).
2. It runs on OpenAI/Sarvam/Synthesia/AWS; this hackathon scores Gemini Enterprise use (25%).
3. The home side overlaps Urban Company/JustDial and the hiring side overlaps Vahan/Apna, so it is weak on innovation.
→ **Reuse the engine, new problem: LifeCall.**
