# LifeCall: build plan, demo and prototype submission

Today: Tue 1 Dec 2026. Build window ends **6 Dec 2026** (event page; confirm on the dashboard once shortlisted). Prototype evaluations run 7–13 Dec. **Start now; don't wait for the shortlist.**

## 0. Before writing code
- [ ] Read the hackathon **Terms & Participation Guidelines** (footer of the event page) on reusing your own earlier code. Plan: new repo, new problem, AgentHire engine reused and credited (as AgentHire did with SevaMitra).
- [ ] GCP project (e.g. `lifecall-hack`), billing on; enable **Vertex AI / Gemini API, Cloud Run, Firestore (Native), Pub/Sub, BigQuery, Secret Manager, Places API (New), Artifact Registry, Cloud Build**.
- [ ] Gemini Enterprise / Agent Platform access (Agent Engine for the ADK agent) *(verify what the $100 credit / trial covers)*.
- [ ] Fork AgentHire → `lifecall`; keep the git history; add a "What came from earlier work" section to the README.
- [ ] Download the **Blood Bank Directory** CSV (data.gov.in / AIKosh) and the **National Hospital Directory** CSV; filter to Hyderabad, Rangareddy, Medchal-Malkajgiri.
- [ ] Telephony: existing LiveKit Cloud project + Twilio SIP trunk from AgentHire; check Indian number/outbound capacity for **6 concurrent calls**.

## 1. AgentHire → LifeCall reuse map
| AgentHire part | In LifeCall |
|---|---|
| `voice/engine/` data-driven conversation engine | **Keep**; replace the model layer with **Gemini** |
| `voice/kinds.yaml` | **New kinds:** `blood_bank_availability`, `hospital_icu_availability`, `hold_request`, `requester_brief` (see design §7) |
| Per-language style files (te/hi) | Keep; add Tamil later if time allows |
| LiveKit worker + Twilio SIP + dispatch, turn-taking | Keep; swap Sarvam STT/TTS + OpenAI for the **Gemini Live API** realtime model (native audio) |
| `can_dial`, `can_message`, test mode + PIN | Keep; adapt the limits (calls per facility per request, cool-down, max calls per request) |
| Grounding checks (fact ↔ transcript line, number ↔ number said) | Keep; add Hindi/Telugu **number-word normalisation**; outcome schema from design §8.1 |
| Writers (result, comparison) | Swap to **Gemini structured output** |
| Google Places finder | Keep for hospitals and phone refresh; add **directory-based blood bank finder** + matching |
| FastAPI + SSE event bus | Keep; move SQLite → **Firestore** |
| React web (screens per step, Leaflet map, live transcript, Listen live) | Re-skin into the **coordinator console** (request → live calls → results → map → hand-off) |
| Evals (model plays the other side) | Keep; new scenarios: has stock / no stock / only 1 unit / needs requisition / transfers to ICU desk / Hindi reply to a Telugu call / busy / voicemail / wrong number |
| AWS deploy | Replace with **Cloud Run** (API + console) and a long-running worker on Cloud Run or a GCE VM *(LiveKit workers are long-lived processes; check whether Cloud Run with min instances and always-on CPU is enough, else use a small VM)* |
| Synthesia avatar | **Drop** (not needed; saves time and cost) |
| OpenAI web search crawl | Drop |

## 2. Day-by-day plan
### Day 1 (Tue 1 – Wed 2 Dec): foundation and Gemini Live port
- [ ] Repo + GCP set up; secrets in Secret Manager.
- [ ] Ingestion script: directory CSV → cleaned → Firestore `facilities` (with lat/lng, geohash, licensed flag, capabilities); Places matching for phone numbers (store `place_id` only).
- [ ] Model layer → Gemini: `TextConversation` on Gemini (for evals), the LiveKit worker on the Gemini Live realtime model.
- [ ] `blood_bank_availability` kind; one end-to-end test call to my phone in Telugu and Hindi.
- **Done when:** one real call in test mode produces a transcript and a verified outcome JSON.

### Day 2 (Thu 3 Dec): orchestrator and parallelism
- [ ] ADK orchestrator agent with the tools in design §6.1; deploy to Agent Engine (or run locally first, deploy on Day 4).
- [ ] Pub/Sub `call-jobs` → N workers; **6 parallel calls**; results stream to Firestore.
- [ ] Ranking + radius widening (5 → 10 → 20 km); retry once on no answer.
- [ ] Verifier (Gemini structured output + code checks) for blood and ICU kinds.
- **Done when:** one request triggers 6 parallel calls (real + simulated) and returns ranked, grounded results.

### Day 3 (Fri 4 Dec): hold, hand-off, console
- [ ] `hold_request` call-back + SMS/WhatsApp hand-off (via `can_message`).
- [ ] Coordinator console: request (voice/text) → live call tiles with transcripts → results with quotes and "not confirmed" badges → map with status/age → hand-off preview.
- [ ] `hospital_icu_availability` kind ("Do you have an ICU?", transfer to ICU desk).
- [ ] **Shortlist expected by 4 Dec**: redeem the $100 credits; find the prototype submission module and confirm the deadline.
- **Done when:** the full demo flow runs end to end on localhost.

### Day 4 (Sat 5 Dec): deploy, polish, record
- [ ] Deploy to Cloud Run (+ worker host); HTTPS URL for judges; test mode on.
- [ ] BigQuery export of call outcomes (simple shortage view by group/area) for the "impact" shot.
- [ ] Evals green; rehearse the demo 3 times.
- [ ] **Record the 1–2 min demo video**; post on **LinkedIn**.

### Day 5 (Sun 6 Dec): buffer and submit
- [ ] Fix anything found in rehearsal; README with architecture, how to run, what was reused or simulated.
- [ ] **Submit the prototype early** (don't wait for 11:59 PM).

## 3. Testing parallel calls (important practical problem)
In test mode every call rings **one** phone (`DEMO_ROUTE_PHONE`), but the demo needs about 6 simultaneous calls. Options (use a mix):
1. **Friends / extra SIMs** play blood banks: 2–3 real phones receiving real calls. Most convincing.
2. **Simulated facilities:** a second Gemini agent role-plays the blood bank (AgentHire's evals already have a model play the other side). Put it on a LiveKit room or SIP endpoint so the full voice path runs. Each persona gets a scenario: has 3 units / none / 1 unit + needs requisition / transfer to ICU desk / busy.
3. **Label clearly** in the console and the video: "answered by builder (test mode)" / "simulated blood bank". Never present simulated answers as real facilities. **Never call real blood banks in testing.**

## 4. Demo video (1–2 min) shot list
| Time | Shot | Notes |
|---|---|---|
| 0:00–0:15 | Hook: "Midnight. A patient needs O-negative blood. The portal says 'last updated 9 days ago'." | Show the problem; one stat (about 22% rarely or never update) |
| 0:15–0:30 | Coordinator speaks in Telugu; parsed chips appear; read-back confirmation | Shows the Gemini request parser |
| 0:30–1:00 | 6 call tiles light up; live transcripts in Telugu/Hindi; Listen live clip | The "wow": parallel Gemini Live calls |
| 1:00–1:25 | Two confirm; quotes highlighted; one "not confirmed" | Grounded answers |
| 1:25–1:45 | Hold here → call-back → SMS on the phone with address and checklist | Closes the loop |
| 1:45–2:00 | Map refreshes; architecture flash (Gemini Live · ADK on Agent Platform · Firestore · Cloud Run); impact line | Gemini Enterprise capability |
Keep it under 2:00. Subtitles in English for Telugu/Hindi audio.

## 5. LinkedIn post (10% of score), draft
> At 2 am, finding O-negative blood in India still means phoning one blood bank after another. Portals help, but many don't update stock daily.
>
> For #BuildwithGemini I built **LifeCall**: tell it what you need in Telugu, Hindi or English, and it phones nearby licensed blood banks and hospitals **in parallel**, in their language, verifies every answer against what was actually said on the call, holds the best option and sends you the address and checklist.
>
> Built with Gemini Live API, ADK on Gemini Enterprise Agent Platform, Cloud Run and Firestore. Demo: [link]
>
> Thanks @Google Cloud, @YourStory, @Hack2skill. #BuildwithGemini #GeminiEnterprise #VoiceAI #HealthTech

(Tag the real company pages when posting.)

## 6. Prototype submission checklist
- [ ] Working prototype URL (test mode on) + repo link
- [ ] 1–2 min demo video (unlisted YouTube/Drive link, as the form asks)
- [ ] LinkedIn post live with tags + #BuildwithGemini
- [ ] README: problem, architecture, Gemini usage, how to run, **what is reused / simulated / real**, safety (test mode, no real facilities called)
- [ ] Any updated deck if the form asks for one
- [ ] Mark the submission for evaluation (if the form has that option again)

## 7. Risks and mitigations
| Risk | Mitigation |
|---|---|
| Gemini Live quality in Telugu/Hindi over 8 kHz phone audio | Test on Day 1; tune prompts/style files; keep Sarvam STT as a fallback only if allowed and needed (Gemini must stay central) |
| Concurrency: 6 calls at once (SIP trunk, LiveKit, quotas) | Check limits Day 1; demo with 3 real + 3 simulated if needed |
| Long-lived LiveKit worker on Cloud Run | Use min instances + CPU always allocated, or a small GCE VM |
| Directory data quality (missing lat/lng, stale numbers) | Clean the Hyderabad subset by hand; Places phone refresh |
| Eka Care / e-RaktKosh API access | Optional; skip layer 3 for the prototype |
| Places caching terms | Store only `place_id`; fetch details fresh |
| Shortlist arrives late (4 Dec) → only 2 days | Already building from 1 Dec |
| Ethical concerns (AI calling hospitals) | Test mode, simulated facilities, AI disclosure, no real calls during the hackathon |
| Rule on code reuse | Read the Terms; credit AgentHire; problem and kinds are new |

## 8. Open questions
1. Exact prototype submission deadline and form fields (visible after shortlisting).
2. Does the $100 credit cover Gemini Enterprise / Agent Engine, or only Vertex AI usage?
3. Should the agent disclose "AI assistant" at the start of every call (recommended) or only when asked?
4. Which Gemini Live model and voice for Telugu/Hindi on phone audio (check current model list and language support)?
5. Register the ADK agent inside the Gemini Enterprise app for extra capability points?
6. Twilio vs an Indian SIP provider (Exotel/Plivo) for realistic Indian caller ID and cost.

## 9. Decisions log
- 1 Dec: event analysed; first idea **Nirikshak** (PS 02) submitted with deck.
- 1 Dec: alternatives explored (see `02_idea_journey.md`); the blue-collar job idea rejected over Vahan/Apna.
- 1 Dec: AgentHire shared → decision to reuse its engine, not resubmit it.
- 1 Dec: **LifeCall** (PS 04) chosen; deck + form rebuilt and submitted.
- 1 Dec 14:49 IST: re-submitted with the data sources slide and updated fields (final).
