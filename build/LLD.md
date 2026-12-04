# LifeCall: LLD (low-level design)

_Status: v1, agreed 4 Dec 2026. It implements `HLD.md`. Data sources are in `DATA_SOURCES.md`; stack and versions are in `TECH_STACK.md`._

## 1. Repo
- **The `Gemini_Hack/` folder becomes the git repo.** `docs/` and `build/` stay where they are, and the code goes next to them.
- It's a **new repo: modules are copied in from AgentHire** (`../Equal_Hack`), not forked. The README credits AgentHire and SevaMitra.

```
Gemini_Hack/
  docs/  build/                 design docs (already here)
  config.yaml                   product rules (no secrets)
  .env.example                  names only; real values in .env (git-ignored)
  pyproject.toml
  backend/
    main.py                     FastAPI app factory, routes, lifespan (scheduler, LiveKit client)
    settings.py                 the only reader of .env + config.yaml
    store.py                    Firestore client + typed helpers (the only DB access)
    models.py                   Pydantic models shared across modules (§4)
    llm.py                      google-genai (Vertex) client: complete(), structured()
    intake.py                   request parsing (audio or text → ParsedRequest)
    sources/eraktkosh.py        directory + stock adapter (DATA_SOURCES §2.1–2.2)
    sources/places.py           geocode + contact refresh (§2.3)
    sources/eka.py              Eka blood-bank search (§2.4, Day-1 test)
    facilities.py               find (radius), rank (§7), build_batch
    persona.py                  builds simulated-blood-bank personas
    batch.py                    parallel call fan-out, call state machine, retry, stop rule
    calls.py                    Dialler: rooms, dispatch, SIP dial, listen tokens
    guardrails.py               can_dial, can_message
    verifier.py                 transcript → CallOutcome (Gemini) + grounding checks
    text_match.py               quote matching + number words (te/hi/en)
    messages.py                 Twilio SMS (only via can_message)
    events.py                   event bus, POST /internal/events, SSE stream
    mode.py                     test-mode switch (PIN)
    agent/coordinator.py        ADK LlmAgent, runner, per-request session
    agent/tools.py              the 7 ADK tools (§6)
    jobs/refresh.py             daily directory refresh + geocoding
    tests/
  voice/
    engine/                     kinds.py, state.py, tools.py, prompt.py, speech_text.py, opening_check.py
    kinds.yaml                  blood_bank_availability, hold_request (§8)
    style/te.yaml  style/hi.yaml  style/en.yaml
    text_mode.py                TextConversation (shared by worker, CLI and evals)
    worker.py                   caller worker (agent name lifecall-caller)
    facility_worker.py          simulated blood bank (agent name lifecall-facility)
    tests/
  evals/  run.py  scenarios.yaml  tests/
  scripts/  setup_phone.py  check_keys.py  call_me.py  refresh_directory.py
  data/  overrides.yaml  fixtures/ (saved e-RaktKosh responses for tests)
  web/  (React + Vite)
  deploy/  Caddyfile  lifecall-api.service  lifecall-caller.service  lifecall-facility.service
```

## 2. What is copied, changed or new
| Module | From | Change |
|---|---|---|
| `voice/engine/*` | AgentHire | Copied as is. New facts and call types come only from `kinds.yaml`. Keep the test that fails if Indian-script sentences are hard-coded |
| `voice/text_mode.py` | AgentHire | `_complete` uses `llm.complete()` (Gemini, streamed, with function calling) instead of the OpenAI Responses API |
| `voice/worker.py` | AgentHire | Agent name from settings. Reads the new job metadata (§5.1). Voice pipeline set by `VOICE_MODE` (Day-1 test winner). Many jobs at once |
| `voice/style/te.yaml`, `hi.yaml` | AgentHire | Copied; add `en.yaml` |
| `backend/calls.py` | AgentHire + SevaMitra | Adds `dispatch_facility()`. SIP dial uses `wait_until_answered` with a ring timeout (SevaMitra). One room per call |
| `backend/guardrails.py` | AgentHire | `can_dial` gets per-request and per-facility limits and the e-RaktKosh allow-list. `ground_call_result` moves to `verifier.py` |
| `backend/text_match.py` | AgentHire | Adds number words (§9.3) |
| `backend/events.py` | AgentHire + SevaMitra | Keyed by `request_id`; stored in Firestore; replay with `Last-Event-ID`; 15 s heartbeat |
| `backend/mode.py`, `messages.py`, `settings.py` | AgentHire | New keys (§11) |
| `evals/run.py` | AgentHire | New scenarios: one per persona behaviour (§12) |
| `scripts/setup_phone.py` | SevaMitra | Run `--check` first; reuse the existing trunk if it's still there |
| `web/src/components/ListenLive.tsx`, `NightMap.tsx`, `api.ts`, `store.ts`, `format.ts` | AgentHire | Restyled; new screens (§13) |
| Everything else in §1 | New | |

## 3. Process model
| Process | Command | systemd unit |
|---|---|---|
| API + ADK + batch + scheduler | `uvicorn backend.main:create_app --factory --port 8000` | `lifecall-api` |
| Caller worker | `python -m voice.worker start` (`AGENT_NAME=lifecall-caller`) | `lifecall-caller` |
| Facility worker | `python -m voice.facility_worker start` (`AGENT_NAME=lifecall-facility`) | `lifecall-facility` |
| Web | `npm --prefix web run build`; Caddy serves `web/dist` and proxies `/api`, `/internal` | `caddy` |

- **Scheduler:** the directory refresh runs at 06:00 IST inside the API process, using an asyncio loop. No extra service.

## 4. Data model (Pydantic in `models.py`, stored in Firestore)
```python
Group = Literal["A+","A-","B+","B-","O+","O-","AB+","AB-","Oh+","Oh-"]
Component = Literal["PRBC","whole_blood","platelets_sdp","platelets_rdp","ffp","cryo"]
Lang = Literal["te","hi","en"]

class ParsedRequest(BaseModel):
    group: Group; component: Component; units: int
    area_text: str; lat: float; lng: float          # geocoded with Places from area_text
    urgency: Literal["now","today"] = "now"
    start_language: Lang = "te"
    requester_name: str | None = None               # only for a hold, with consent
    requester_phone: str | None = None              # test mode: must be in ALLOWED_NUMBERS
    transcript: str | None = None                   # what Gemini heard

class Facility(BaseModel):            # facilities/{erk_<code>}
    id: str; erk_code: str; name: str; address: str; district_code: int
    category: str; type: Literal["Blood Bank","Blood Storage Unit"]
    erk_phone: str | None; phone_valid: bool
    place_id: str | None; lat: float | None; lng: float | None; geohash: str | None
    latlng_fetched_at: datetime | None; geo_status: Literal["matched","unmatched","pending"]
    active: bool; last_seen_in_directory: datetime; do_not_call: bool = False
    notes: FacilityNotes = FacilityNotes()     # memory: language, extension_hint, no_answer_count

class StockHint(BaseModel):
    facility_id: str | None; name_raw: str; available: bool; units: int | None
    portal_updated_at: datetime; source: Literal["eraktkosh","eka"]

class Call(BaseModel):                # calls/{call_id}
    id: str; request_id: str; facility_id: str; kind: Literal["blood_bank_availability","hold_request"]
    answered_by: Literal["builder_test_mode","simulated"]; behaviour: str | None
    status: Literal["queued","dialling","ringing","in_progress","ended","no_answer","busy","failed","verifying","verified"]
    attempt: int = 1; language: Lang; room: str
    started_at: datetime | None; ended_at: datetime | None
    transcript: list[TranscriptLine] = []      # {line_no, speaker: "agent"|"other", text, t}
    live_facts: list[CollectedFact] = []
    outcome: CallOutcome | None = None

class Request(BaseModel):             # requests/{request_id}
    id: str; need: ParsedRequest
    status: Literal["parsed","confirmed","searching","calling","results_ready","hold_requested","held","notified","no_result","failed"]
    radius_km: float = 5; ranked: list[RankedFacility] = []
    hold_approved_facility: str | None = None
    created_at: datetime; first_confirm_at: datetime | None

class Availability(BaseModel):        # availability/{facility_id}_{group}_{component}
    status: Literal["available","not_available"]; units: int | None
    quote: str; call_id: str; confirmed_at: datetime; expires_at: datetime   # +150 min
```
Other collections:
- `events/{request_id}/items/{seq}`
- `stock_snapshots`
- `audit_log` (every `can_dial` / `can_message` decision, with the reason)

## 5. Calls

### 5.1 Job metadata
**Caller worker** (`lifecall-caller`):
```json
{"call_id": "c_…", "request_id": "r_…", "kind": "blood_bank_availability", "language": "te",
 "facility": {"name": "Aditya Blood Centre", "area": "Abids"},
 "need": {"group": "O-", "component": "PRBC", "units": 2},
 "hold": null, "simulated": true, "time_cap_s": 180}
```
- For `hold_request`, `hold` carries:
  - `{"units", "requester_name", "earlier": {"time", "person"}}`
  - `requester_phone` only if the coordinator ticked "share number".

**Facility worker** (`lifecall-facility`): see §5.3.

### 5.2 `batch.py`
```python
async def start_batch(request_id: str, facility_ids: list[str], kind: str = "blood_bank_availability") -> BatchResult
async def start_call(call: Call) -> None        # one asyncio task per call; strong refs kept in a set
async def on_call_ended(call_id: str) -> None   # from the worker's call.ended event → verifier → availability → events
def    batch_status(request_id: str) -> BatchStatus   # running, confirmed, done
```
- **`start_call`:**
  1. `dialler.open_room(room, metadata)`
  2. dispatch `lifecall-caller` and wait for it to join (10 s)
  3. **real call:** `can_dial(number)` → `create_sip_participant(to=DEMO_ROUTE_PHONE, wait_until_answered=True)` with `ring_timeout_s = 30`, which ends in `no_answer` / `busy` / `failed`
  4. **simulated call:** `dispatch_facility(room, persona)`. For the `no_answer` behaviour nothing is dispatched; the caller's 30 s participant wait expires and the call becomes `no_answer`
- **Stop rule:** `confirmed_count >= 2` means no retries and no new calls. Running tasks are never cancelled.
- **Retry:** a `no_answer` / `busy` call is retried once after 120 s, if the stop rule hasn't fired.
- **Real call:** in each batch the top-ranked facility is called on the builder's phone (`answered_by = builder_test_mode`). The rest are simulated.

### 5.3 Personas (`persona.py`, used by `facility_worker.py`)
```python
Behaviour = Literal["as_portal","none_today","one_unit_needs_form","busy_call_back","no_answer","switch_to_hindi"]
def assign_behaviours(n: int, *, demo_script: bool) -> list[Behaviour]   # demo: fixed order; else weighted random
def build_persona(facility: Facility, hint: StockHint | None, need: ParsedRequest, behaviour: Behaviour, language: Lang) -> Persona
```
`Persona` contains:
- `facility_name` and `area`
- `language`
- `stock`: units of the requested group/component, from the live hint. `none_today` sets it to 0, and `one_unit_needs_form` sets it to 1
- `hold_hours` (2)
- `documents`: requisition form signed by the doctor, patient blood sample for cross-match, ID
- `staff_name` (from a small list of common names)
- `behaviour`

The facility worker turns this into Gemini Live instructions, written as requirements:
- You are the person answering the phone at the blood bank.
- Be brief and busy.
- Answer only what is asked.
- Never volunteer stock.
- Ask who is calling and which hospital the patient is in.
- Follow the behaviour.

The persona's own transcript is not saved. Only the caller's transcript is evidence.

## 6. ADK coordinator (`agent/coordinator.py`, `agent/tools.py`)
- **Agent:** `LlmAgent(name="lifecall_coordinator", model=LLM_MODEL_ORCHESTRATOR, tools=[...])`.
- **Runner:** `InMemorySessionService`, one session per request, run as a background task.
- **Callbacks:** `before_tool_callback` and `after_tool_callback` emit `agent.step` events.

**Instruction (requirements):**
- Find blood for the confirmed request.
- Use the tools in a sensible order.
- Call at most the first batch, unless widening is enabled.
- Never state a fact that is not in a verified outcome.
- Finish with a 3-line ranked summary.
- For a hold, act only after the coordinator's approval arrives as a message.

```python
async def find_facilities(request_id: str, radius_km: float = 5.0) -> dict
    # → {"count": int, "facilities": [{"facility_id","name","distance_km","category","type"}]}
async def fetch_stock_hints(request_id: str) -> dict
    # → {"source": "eraktkosh"|"eka", "hints": [{"facility_id","available","units","age_min"}], "stale_fallback": bool}
async def rank_facilities(request_id: str) -> dict
    # → {"ranked": [{"facility_id","score","reasons":[str]}]}; saved on the request
async def place_calls_batch(request_id: str, facility_ids: list[str]) -> dict
    # → {"calls": [{"call_id","facility_id","answered_by"}], "refused": [{"facility_id","reason"}]}   (can_dial inside)
async def wait_for_results(request_id: str, timeout_s: int = 360) -> dict
    # → {"done": bool, "confirmed": int, "outcomes": [CallOutcomeSummary]}; returns early per HLD §4 step 7
async def request_hold(request_id: str, facility_id: str) -> dict
    # refuses unless request.hold_approved_facility == facility_id (set only by POST /api/requests/{id}/hold)
async def notify_requester(request_id: str, facility_id: str) -> dict
    # refuses unless a verified hold outcome exists (or the coordinator chose "send without hold"); can_message inside
```
- **The map isn't an agent tool.** Pins update automatically from `call.outcome` events.
- **Resuming the agent:** `POST /api/requests/{id}/hold` sets `hold_approved_facility` and sends the agent the message "Coordinator approved a hold at {facility_id}".

## 7. Ranking (`facilities.py`)
```
score = 3.0 * our_confirmation_fresh(< 150 min)
      + hint_weight * portal_says_available          # 1.5 if age < 6 h, 0.75 if < 24 h, else 0
      + 1.0 * (type == "Blood Bank")                 # a storage unit may not hold every component
      - 0.3 * distance_km
excluded: inactive, unmatched geo, do_not_call, called for the same need in the last 30 min with "not available"
```
- `build_batch(ranked, 6)` gets the contact details from Places for each facility. It drops any that is `CLOSED_PERMANENTLY` and fills its place from the rest of the ranking.

## 8. Call types (`voice/kinds.yaml`, AgentHire format)
```yaml
blood_bank_availability:
  channel: phone
  acting_for: a patient's family or treating hospital that urgently needs blood
  counterpart: staff at a licensed blood bank, often busy
  goal: Find out whether the requested blood component of the requested group is available now, how many units, whether it can be held, and what must be brought.
  facts:
    - {name: available, description: Whether they have the requested group and component right now (yes or no)}
    - {name: units, description: How many units they have of it; 0 if none}
    - {name: hold_possible, description: Whether they will keep units aside for this patient; no if none available}
    - {name: hold_until, description: Until what time they will hold them, if they will, required: false}
    - {name: documents, description: What the family must bring (forms, sample, ID), if any available, required: false}
    - {name: contact_person, description: Name of the person speaking, required: false}
    - {name: charges_mentioned, description: Any charge they mention, only if they mention it, required: false}
  opening_requirements:
    - Say you are calling about an urgent blood requirement for a patient
    - Ask whether they have the requested group and component available right now
  opening_must_not:
    - claim to be a person or give a personal name
    - mention money or price
    - give the patient's name
  withheld: [patient name, requester phone]
  rules:
    - If asked whether you are a person, a robot or an AI, say plainly that you are an AI assistant calling for the family. Never claim to be human.
    - Ask one thing at a time; they are busy. Ask only what is needed.
    - Never negotiate or ask about price; if they mention a charge, just note it.
    - Never give medical advice or suggest another blood group or component.
    - Never promise anything on the family's behalf.
    - If they ask to call back later or transfer you, accept and note when.
  end_when: Availability is known (and, if available, units, hold and documents), or they asked you to call back, or it is a wrong number.
  tools: [record_fact, set_outcome, end_conversation]

hold_request:
  channel: phone
  acting_for: the same family, following up an earlier call to this blood bank
  counterpart: staff at the blood bank called earlier
  goal: Ask them to hold the units discussed earlier for this patient and confirm until when and what to bring.
  facts:
    - {name: hold_confirmed, description: Whether they agreed to hold the units}
    - {name: hold_until, description: Until what time}
    - {name: units_held, description: How many units they will hold}
    - {name: documents, description: What the family must bring, required: false}
  opening_requirements:
    - Mention the earlier call (its time, and the person's name if known) and the group and component
    - Ask them to hold the units under the patient's name you are given
  opening_must_not: [claim to be a person, mention money or price]
  withheld: [requester phone unless shared]
  rules: same as blood_bank_availability
  end_when: The hold is confirmed or refused, with a time if confirmed.
  tools: [record_fact, set_outcome, end_conversation]
```
- The live `set_outcome` values (engine) are: `available`, `not_available`, `call_back_later`, `wrong_number`, `refused`, `unclear`.

## 9. Verifier (`verifier.py`)

### 9.1 Output schema (Gemini structured output; the model is `LLM_MODEL_WRITER`)
```python
class Fact(BaseModel):
    field: Literal["available","units","hold_possible","hold_until","documents","contact_person","charges_mentioned",
                   "hold_confirmed","units_held"]
    value: str | int | list[str]
    quote: str            # exact words from the other side's line
    line_no: int
    confirmed: bool = False   # set by code only; the model's value is ignored

class CallOutcome(BaseModel):
    outcome: Literal["confirmed_available","not_available","call_back_later","wrong_number","no_answer","refused","unclear"]
    facts: list[Fact]
    language: Lang
    summary_en: str        # one line for the console; built only from confirmed facts after the checks
```
- **Input:** the numbered transcript (speaker + text), the call type, the need, and the facts recorded live.

### 9.2 Code checks (`ground_call_result`, ported)
A fact is `confirmed` only if all of these hold:
1. `line_no` exists **and its speaker is `other`**. Our agent's own words never count.
2. `quote_in_line(quote, line.text)`: at least 60% word overlap, or an exact match for quotes of 3 words or fewer. Normalised, with Telugu and Devanagari ranges.
3. **Numbers:** for `units`, `units_held` and `hold_until`, the value must be one of the numbers in the quote, read by `numbers_in(text)`, which understands digits and number words.
4. **Booleans:** a yes/no word must be present (`haan`, `avunu`, `undi`, `ledu`, `nahi`, `yes`, `no`, …), or the quote must contain the number.

After the checks:
- **`confirmed_available`** stands only if `available = yes` and `units ≥ 1` are both confirmed. Otherwise it is downgraded to `unclear`.
- Unconfirmed facts are kept and shown as "not confirmed".

### 9.3 Number words (`text_match.numbers_in`)
| | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| en | one | two | three | four | five | six | seven | eight | nine | ten |
| hi (Latin) | ek | do | teen | chaar/char | paanch/panch | chhe/chhah | saat | aath | nau | das |
| hi (Devanagari) | एक | दो | तीन | चार | पांच/पाँच | छह/छः | सात | आठ | नौ | दस |
| te (Latin) | okati/oka | rendu | moodu/mudu | naalugu/nalugu | aidu/ayidu | aaru | edu | enimidi | tommidi | padi |
| te (Telugu) | ఒకటి/ఒక | రెండు | మూడు | నాలుగు | ఐదు | ఆరు | ఏడు | ఎనిమిది | తొమ్మిది | పది |

- Also covered: 11–24 in each language (for units and clock hours), and "half" (`aadha`, `ara`).
- **Times:** "2 baje", "rendu gantalaki", "2 pm" and "14:00" all read as hour 2/14. `hold_until` passes if its hour matches either form.
- A table-driven test covers every cell.

## 10. API
| Method | Path | Who | Does |
|---|---|---|---|
| POST | `/api/requests/parse` | console | Audio (webm) or `{text}` → `ParsedRequest` (Gemini Flash, audio in, schema out; area geocoded) |
| POST | `/api/requests` | console | Confirmed `ParsedRequest` → `request_id`; starts the ADK run |
| GET | `/api/requests/{id}` | console | Snapshot: request, ranking, calls, outcomes |
| GET | `/api/requests/{id}/events` | console | SSE (`Last-Event-ID` / `?after=`), 15 s heartbeat |
| POST | `/api/requests/{id}/hold` | console | `{facility_id, requester_name, share_phone}`; approves the hold and resumes the agent |
| GET | `/api/calls/{id}/listen` | console | Listen-only LiveKit token |
| GET | `/api/facilities` | console | Facilities with pins and the latest availability (for the map) |
| GET/POST | `/api/mode` | console | Test-mode state; switching needs `TEST_MODE_PIN` |
| POST | `/agent-api/{tool}` | Agent Engine | Runs one of the 7 tools (§6) for the deployed agent (`AGENT_API_TOKEN`); the same guarded functions as the local runner |
| POST | `/internal/events` | workers | Event in (`INTERNAL_API_TOKEN`) |
| POST | `/internal/refresh` | admin | Run the directory refresh now |
| GET | `/health` | Caddy | Liveness |

## 11. Configuration
**`config.yaml`:**
```yaml
calls:   {time_cap_s: 180, wrap_up_s: 150, ring_timeout_s: 30, retry_after_s: 120, agent_join_timeout_s: 10}
batch:   {size: 6, stop_after_confirmed: 2, wait_timeout_s: 360, radius_steps_km: [5, 10, 20], widening: false}
ranking: {fresh_confirm_min: 150, hint_fresh_h: 6, hint_stale_h: 24}
availability: {ttl_min: 150}
sources: {eraktkosh: {state: 36, districts: [902, 908, 920], min_interval_s: 1, stock_cache_s: 600, refresh_at: "06:00"},
          places: {regeocode_days: 25}, stock_source: eraktkosh}     # or eka after the Day-1 test
voice:   {default_language: te, end_of_turn_max_delay_s: 1.5, opening_pause_s: 1.0}
demo:    {script: true, behaviours: [as_portal, none_today, one_unit_needs_form, switch_to_hindi, no_answer]}
```
**New `.env` names, beyond TECH_STACK §9:** `GOOGLE_MAPS_API_KEY`, `EKA_CLIENT_ID`, `EKA_CLIENT_SECRET`, `AGENT_NAME`, `FACILITY_AGENT_NAME`.

## 12. Tests and evals
- **Unit tests (no network):**
  - `can_dial` reroutes and refuses correctly
  - `numbers_in` (the table above)
  - grounding: quote from the agent's line → refused; wrong number → refused
  - e-RaktKosh parsing from saved fixtures (2 and 4 Dec responses)
  - ranking
  - batch stop rule and retry, with a fake dialler
  - the kinds-loader test (no hard-coded Indian-script sentences)
  - `request_hold` refuses without approval
- **Text evals (`python -m evals.run`):** a Gemini model plays each persona behaviour, in te, hi and en, against `TextConversation`. Each scenario passes if:
  - the required facts are recorded
  - the outcome is right
  - no price talk
  - no claim to be human (and it says it's an AI when asked)
  - the verifier confirms the facts

  Results go to `evals/last_run.md`.
- **Voice check:** `scripts/call_me.py` places one real call to `DEMO_ROUTE_PHONE`, and one simulated call runs against the facility worker.
