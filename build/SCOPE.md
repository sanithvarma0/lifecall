# LifeCall: Scope

_Status: agreed 2 Dec 2026 (v1). Source of truth for what the prototype builds. Product background: `../docs/04_lifecall_solution_design.md`._

## Goal
A working prototype and a 1–2 minute demo video, both submitted by **6 Dec 2026**. One requester asks for emergency blood by voice. LifeCall phones **6 blood banks at once** in their language and shows **answers proven by the words said on the call**. It requests a hold and texts the address and document checklist.

**Constraints:** solo builder, about 4 days, $100 Google Cloud credit. Judging weights: Gemini capability 25% and execution 25%, so a reliable demo path and visible Gemini use come before breadth.

## Decisions behind this scope
| Topic | Decision |
|---|---|
| Modes | **Blood is core.** ICU beds are a stretch goal. |
| Languages | **Telugu, Hindi, English** (including code-mixed speech). Tamil is roadmap. |
| Demo calls | **1–2 real calls** to the builder's phone(s) over Twilio SIP. The rest are **simulated blood banks** (Gemini personas on LiveKit). Every call is labelled as one or the other. |
| Infrastructure | **Lean:** ADK orchestrator, Gemini Live, Gemini structured output, Firestore, one Compute Engine VM, in-process fan-out of calls (see TECH_STACK.md). Pub/Sub, BigQuery and Agent Engine are stretch goals. |

## In scope (must have, in demo order)
1. **Request**
   - The coordinator speaks or types the need in the web console.
   - Gemini structured output extracts group, component, units, area/location and urgency.
   - The console shows the parsed fields as chips and reads the request back. Nothing is called until the coordinator confirms.
2. **Find**
   - The facility list is **live from e-RaktKosh**: about 150 licensed blood centres across Hyderabad, Rangareddy and Medchal-Malkajgiri, refreshed daily and geocoded with Google Places. It also serves as the **dial allow-list**. See `DATA_SOURCES.md`.
   - Facilities are filtered within **5 km** and ranked with a simplified version of the design §5 score: distance, component capability, 24x7, the e-RaktKosh stock hint (weighted by its age), recent confirmation.
3. **Call**
   - **6 calls run in parallel.** Each call is one Gemini Live conversation driven by the `blood_bank_availability` call type.
   - The questions: in stock now, how many units, can they hold it and until when, which documents to bring, and the name of the person speaking.
   - The call follows the other side's language switches.
   - The agent never claims to be human. If asked, it says plainly that it is an AI assistant.
   - Each call starts in the language the coordinator picks with the request (Telugu by default).
4. **Simulated blood banks**
   - Gemini plays the blood bank over LiveKit, so the full voice path runs.
   - The personas give different outcomes: has 3 units / none / 1 unit + needs a requisition form / busy or no answer / switches to Hindi.
5. **Verify**
   - After each call, the transcript goes through Gemini structured output to produce the outcome JSON (design §8.1).
   - Code then checks it: each quote must exist in the cited line, and each number must match the number said, including Hindi/Telugu number words.
   - Anything that fails the check shows as **"not confirmed"**.
6. **Console (React)**
   - Live call tiles with status and a running transcript.
   - Ranked results that show each fact with its quote.
   - A map with pins coloured by outcome.
   - KPIs: calls live, confirmed, time to first confirmation.
   - Per-turn latency (median and p90) and a **cost-per-search** panel built from real usage (judges' feedback).
   - A **Safeguards** screen: consent, AI disclosure, test mode, dial allow-list, hold confirmation, data retention.
   - Simulated blood banks play hospital background noise (the noisy-line test).
7. **Hold and hand-off**
   - The coordinator picks a facility and a `hold_request` call-back goes out.
   - An **SMS** with the facility name, address, map link, hold-until time and document checklist goes to the builder's phone.
8. **Orchestration on ADK**
   - An ADK agent (Gemini) plans the search and calls the tools: find, rank, place the calls, collect results, request a hold, notify.
   - Only the call tools can dial, and only through `can_dial()`.
9. **Safety**
   - **Test mode is on by default.** Real calls and SMS go only to `DEMO_ROUTE_PHONE` / `ALLOWED_NUMBERS`.
   - Every answer is labelled "answered by builder (test mode)" or "simulated blood bank".
   - The test-mode switch is PIN-locked.
   - Phone numbers are masked in the UI.
10. **Deploy and submit**
    - One Compute Engine VM serves the API, the voice worker and the console over HTTPS (see DEPLOYMENT.md).
    - README covering what is built, reused, simulated and on the roadmap.
    - The demo video and the LinkedIn post.

## Stretch (only after the must-have path works end to end, in this order)
1. **Radius widening** 5 → 10 → 20 km when fewer than 2 facilities confirm. A simulated "nobody nearby" case shows it.
2. **ICU bed mode:** a `hospital_icu_availability` call type ("Do you have an ICU?", transfer to the ICU desk) plus a simulated hospital, with bed pins on the map.
3. ~~Deploy the ADK orchestrator to Agent Engine~~. Moved into the plan as a 1.5 h Sunday block (BUILD_PLAN), with the in-process runner as the fallback.
4. **Google Places phone refresh**, storing only `place_id`.
5. **Pub/Sub** fan-out of calls to separate workers.
6. **BigQuery** export of call outcomes, for a "shortage hotspots" shot.
7. Grounding on transfusion policy.

## Out of scope (stated as roadmap in the README and video)
- Calling real blood banks or hospitals, at any time.
- Tamil and other languages beyond Telugu, Hindi and English.
- WhatsApp hand-off (SMS only).
- Using e-RaktKosh / Eka Care stock data.
- Cities other than Hyderabad, Rangareddy and Medchal-Malkajgiri.
- User accounts, multiple organisations, authentication beyond the test-mode PIN.
- Oxygen, ventilators, dialysis, donor mobilisation, organ coordination.
- Mobile app (the web console only).
- Registering the agent in the **Gemini Enterprise app**. Pay-as-you-go needs purchased prepaid credits (at least $5), which the hackathon credit most likely doesn't cover, and it's unclear whether pay-as-you-go licences can register custom ADK agents (checked 4 Dec). Possible after submission, for demo day.

## Promised in the submission but not core (be honest about these)
| Promised | Prototype |
|---|---|
| ICU beds | Stretch; otherwise roadmap |
| Tamil | Roadmap |
| Pub/Sub, BigQuery | Stretch; otherwise "designed, not built" |
| SMS **or WhatsApp** | SMS only |
| Cloud Run | One Compute Engine VM (a long-lived voice worker plus in-process SSE). Cloud Run is roadmap |
| Gemini Live for every call | Decided by the Day-1 test. Gemini Live always voices the simulated blood banks |
| Calls to real facilities | Test mode: builder's phone plus simulated facilities, clearly labelled |

## Definition of done (for the demo)
- [ ] A spoken Telugu request is parsed and read back correctly.
- [ ] 6 calls start within 30 s of confirmation and run in parallel (1–2 real, the rest simulated).
- [ ] At least 2 facilities come back **confirmed**, with quotes. At least 1 shows **"not confirmed"**.
- [ ] A hold call-back completes, and an SMS arrives on the builder's phone.
- [ ] The map updates from the call outcomes.
- [ ] Everything runs on a public HTTPS URL with test mode on.
- [ ] Text evals pass for the blood-bank scenarios.

## Open questions affecting scope
1. ~~Where is the AgentHire code?~~ Answered: `../Equal_Hack` (AgentHire, main base) and `../sevamitra-main` (telephony setup and patterns). See `REFERENCE_PROJECTS.md`.
2. The hackathon Terms on reusing your own earlier code.
3. Gemini Live quality in Telugu/Hindi on phone audio. This is tested first; if it is poor, scope changes.
4. ~~Shortlisted?~~ Yes (2 Dec); the $100 credit is redeemed. Still open: the exact deadline time and the form fields for submitting the prototype.
