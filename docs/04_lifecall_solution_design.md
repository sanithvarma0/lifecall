# LifeCall: solution design

> Status: **design, not yet built**. Anything marked *(verify)* needs checking against current docs or the real data before relying on it. Facts that were in the submission are in `03_lifecall_submission.md`. This file is the engineering plan behind them.

## 1. One-line pitch
**One request. Ten calls at once. Confirmed blood or ICU bed in minutes.** A voice agent that phones blood banks and hospitals in parallel, in their language, verifies every answer against the call transcript, holds the best option and hands the family an address and checklist.

## 2. Users and scenarios
| User | Situation | What they need |
|---|---|---|
| Hospital patient coordinator / blood-bank liaison | A patient needs blood or ICU transfer; the in-house blood bank is short | Fast, confirmed options without spending an hour on the phone |
| Family member / attendant | Told "arrange 2 units of O-negative" at night | One place to ask, in their language, and a clear "go here, carry this" |
| Ambulance dispatcher | Needs an ICU bed before choosing where to drive | Bed availability confirmed in minutes |
| (Later) Insurer/TPA emergency desk, state blood council | Oversight and analytics | Live availability feed, shortage hotspots |

**Modes:** `blood` (blood group + component + units) and `bed` (ICU / ventilator ICU / NICU / PICU).

## 3. End-to-end flow
1. **Request.** The requester speaks or types the need in the web console (or later via phone/WhatsApp). Gemini extracts a structured request and **reads it back for confirmation** (as AgentHire's brief does).
2. **Find.** Licensed facilities within **5 km** of the location, using the data layers in §4. Rank call order (§5).
3. **Call.** Batch of **5–10 parallel calls**. Each call is one Gemini Live conversation in the facility's likely language, following a requirements-style conversation kind (§7).
4. **Verify.** After each call, the transcript → structured outcome (Gemini structured output) → **code check**: every fact must quote a line that exists in the transcript, and every number must match the number said. Failures become "not confirmed".
5. **Choose.** Ranked results stream to the console as they arrive (confirmed first, then by distance, units, hold time). The requester picks one.
6. **Hold.** The agent calls the chosen facility back to request a hold under the requester's name/phone and confirms the hold time.
7. **Hand-off.** SMS/WhatsApp to the requester: facility name, address, map link, contact, hold-until time, **document checklist** (e.g. requisition form signed by the treating doctor, patient blood sample for cross-match, ID, as stated by the facility on the call).
8. **Widen.** If nobody confirms: 10 km, then 20 km, with the next batch.
9. **Map.** Every outcome updates the live availability map (time-stamped, with an expiry).

## 4. Data sources

### 4.1 Blood: four layers
| Layer | Source | Use | Notes |
|---|---|---|---|
| 1. Who to call | **Govt. Blood Bank Directory** (National Health Portal dataset on data.gov.in / AIKosh: "Blood Bank Directory (updated till last month)") | Base list of **licensed** blood banks with geo-location; also the **dial allow-list** | AIKosh describes it as a state/city-wise list with address, geo location, contact details, pin code, email, website. Expected columns *(verify against the CSV)*: name, state, district, city, address, pincode, contact/mobile/helpline, email, website, category (Govt/Private/Charitable/Red Cross), component separation (Y/N), apheresis (Y/N), service time, licence no., latitude, longitude. Some rows have missing or wrong lat/lng, so clean and geocode them |
| 2. Current phone numbers | **Google Maps Places API (New)**: Text Search "blood bank" with a location bias circle | Fresh phone numbers and opening hours | Match to layer 1 by fuzzy name (e.g. rapidfuzz `token_set_ratio ≥ 80`) and distance ≤ 300 m. Prefer the Places phone if matched; otherwise the directory phone |
| 3. Who to call first | **e-RaktKosh reported stock** | Ranking hint only, **never shown as an answer** | Often stale (about 22% of banks rarely or never update). Possible API route: Eka Care ABDM-connect blood bank APIs (state/district or GPS + radius + blood group + component) *(access may need an application; skip for the prototype if slow)* |
| 4. Our own data | LifeCall call results | The **live availability map**; boosts recently confirmed facilities | Time-stamped with an expiry (§8) |

### 4.2 ICU beds
1. **Google Places**: hospitals within 5 km (`includedType: hospital`, or text search "multispeciality hospital").
2. **Filter** by facility type and services using the **National Hospital Directory with Geo Code** (AIKosh/NHP: facility type, ownership, services) plus name heuristics (drop clinics, dental, eye, diagnostics).
3. The call opens with **"Do you have an ICU?"** and asks to be **transferred to the emergency/ICU desk** (Places numbers usually reach reception).
4. Results feed the same map.

### 4.3 Prototype scope
- **Hyderabad only**: Hyderabad, Rangareddy and Medchal-Malkajgiri districts.
- Download the directory CSVs manually (the cloud sandbox can't reach data.gov.in), clean them, load into Firestore.
- For a few dozen facilities, an in-memory haversine filter is enough; use geohash queries in Firestore for scale (store `geohash` + `lat`/`lng`; use geofire-style bounds).

### 4.4 Google Maps Platform terms (important)
- **Place IDs may be stored indefinitely.** Most other Places content (phone, ratings, opening hours) **must not be cached long term**; latitude/longitude may be cached for a limited period *(verify current terms)*.
- Design: store `place_id` on the facility record; **fetch Place Details fresh** when building a call batch; store our own call results freely (they're ours).

## 5. Search and ranking logic
```
radius_steps_km = [5, 10, 20]
batch_size = 6            # limited by concurrent telephony lines
stop_when = confirmed_count >= 2 or all candidates called

candidates = licensed facilities within radius
             - do-not-call list
             - facilities called for the same (group, component) in the last 30 min with "not available"
             - facilities outside service hours (if known and not 24x7)

score = 3.0 * fresh_confirmed_by_us(group, component, < 3h)
      + 1.5 * eraktkosh_reports_stock(group, component)     # hint only
      + 1.0 * has_component_capability(component)            # e.g. component separation for PRBC/platelets; apheresis for SDP
      + 0.5 * is_24x7
      - 0.3 * distance_km
call order = sort by score desc
```
- Calls run in parallel within a batch; results stream to the console.
- **No answer / busy:** retry once after 2 min; then mark "not confirmed".
- **Call back later:** schedule one callback within the requester's urgency window.

## 6. Agent architecture (Gemini Enterprise)

```
Coordinator console (React) ──HTTPS──▶ Cloud Run API (FastAPI) ──▶ Firestore (requests, calls, availability, audit)
       ▲  SSE live events                     │
       │                                      ▼
       │                         ADK Orchestrator agent (Gemini)  ── tools ──▶ find_facilities / rank / place_calls_batch /
       │                         (Agent Platform / Agent Engine)                wait_for_results / request_hold / notify_requester / update_map
       │                                      │ publish call jobs
       │                                      ▼
       │                                 Pub/Sub "call-jobs"
       │                                      │
       │                                      ▼
       │                    LiveKit voice workers ×N (Cloud Run / VM) ── Gemini Live API (native audio)
       │                                      │ Twilio SIP trunk
       │                                      ▼
       │                            Real phones at blood banks / hospitals (test mode: my phone)
       │                                      │ transcript
       │                                      ▼
       └──────────── Verifier (Gemini structured output + code checks) ──▶ Firestore outcome + map ──▶ BigQuery (analytics)
SMS / WhatsApp hand-off ◀── notify_requester
Secret Manager · IAM · dial allow-list · rate limits · audit trail
```

**Gemini usage (this carries the 25% "Gemini Enterprise capability" score):**
- **Gemini Live API (native audio):** every phone call; multilingual; interruptions; hold music and transfers. Via LiveKit's Google plugin realtime model *(verify current class name, e.g. `livekit.plugins.google…RealtimeModel`, and supported Indian languages)*.
- **Gemini (text) structured output:** the request parser (voice/text → request JSON) and the call outcome writer (transcript → outcome JSON with quotes).
- **ADK orchestrator** on **Gemini Enterprise Agent Platform** (deploy to Agent Engine). Optionally register the agent in the **Gemini Enterprise app** so a coordinator can start a search from the Gemini Enterprise chat, a strong capability demo *(verify how ADK agents are registered in Gemini Enterprise)*.
- **Gemini Enterprise grounding:** answers on transfusion policy and facility directory facts (e.g. "what documents are usually needed?"), always marked as general guidance, not the facility's answer.

### 6.1 Orchestrator tools (proposed signatures)
```python
find_facilities(mode: "blood"|"bed", lat: float, lng: float, radius_km: float,
                group: str|None, component: str|None, bed_type: str|None) -> list[Facility]
rank_facilities(request_id: str, facilities: list[str]) -> list[str]          # ordered facility ids
place_calls_batch(request_id: str, facility_ids: list[str], kind: str) -> list[str]   # call ids; publishes to Pub/Sub; guarded by can_dial
wait_for_results(request_id: str, timeout_s: int = 90) -> list[CallOutcome]   # returns finished outcomes so far
request_hold(request_id: str, facility_id: str) -> HoldOutcome                # places a hold_request call
notify_requester(request_id: str, facility_id: str) -> None                   # SMS/WhatsApp hand-off; guarded by can_message
update_map(outcome: CallOutcome) -> None
```
Only `place_calls_batch` / `request_hold` can dial, and only through `can_dial()` (same pattern as AgentHire).

## 7. Conversation kinds (requirements, not scripts; same style as AgentHire `voice/kinds.yaml`)
```yaml
blood_bank_availability:
  role: an assistant calling a licensed blood bank on behalf of a patient's family or hospital in an emergency
  language: start in the facility's likely language (from area); follow if they switch (Telugu/Hindi/English mix)
  must_disclose: it is an AI assistant calling about an urgent blood requirement, if asked or at start (decide policy)
  goals:
    - confirm whether {component} of group {group} is available right now
    - number of units available
    - whether they can hold units for this patient and until what time
    - documents/samples the family must bring (requisition form, sample for cross-match, ID)
    - name of the person speaking and best number to call back
  rules:
    - ask only what is needed; be brief; they are busy
    - never negotiate or ask about price; if they mention charges, just note them
    - never promise anything on their behalf; never claim to be human
    - do not give medical advice or suggest other blood groups
    - end only once the outcome is known (available / not available / call back / wrong number)
  outcome_fields: [available, units, hold_possible, hold_until, documents, contact_person, callback_number, charges_mentioned]

hospital_icu_availability:
  role: an assistant calling a hospital to check for an emergency ICU bed
  goals:
    - first ask whether they have an ICU; if yes ask to be transferred to emergency/ICU desk
    - confirm whether a {bed_type} bed is free now, and whether they will accept the patient
    - what to bring / admission requirements (cashless insurance accepted? deposit?), noting not negotiating
    - contact person and direct number
  rules: same as above

hold_request:
  role: call back the chosen facility to request a hold
  goals:
    - restate the earlier conversation (time, person) and request a hold for {units}/{bed} under {requester_name}, phone {requester_phone}
    - confirm hold-until time and documents
  rules: same; if they refuse, record and return
```
Ported from AgentHire: per-language style files (everyday Telugu/Hindi register, not textbook), code-mixed speech, follow language switches.

## 8. Data model (Firestore, proposed)
```
facilities/{facility_id}
  name, type: "blood_bank"|"hospital", category, licensed: bool, licence_no
  address, district, pincode, lat, lng, geohash
  directory_phone, place_id (stored), has_component_sep, has_apheresis, has_icu (from NHD/heuristic/call), is_24x7
  languages_hint: ["te","hi","en"], do_not_call: bool, source: "nhp_directory"|"nhd"|"places"

requests/{request_id}
  mode, group, component, units, bed_type, urgency, lat, lng, area_text
  requester: {name, phone, consent_sms: bool}, language
  status: "searching"|"options_ready"|"hold_requested"|"held"|"closed"|"failed"
  radius_km, created_at, first_confirm_at

calls/{call_id}
  request_id, facility_id, kind, dialled_number (masked in UI), started_at, ended_at, status
  outcome: CallOutcome (below), transcript: [{line_no, speaker, text, t}]
  test_mode: bool, answered_by: "facility"|"builder (test mode)"|"simulated agent"

availability/{facility_id}_{group}_{component} or {facility_id}_bed_{bed_type}
  status: "available"|"not_available"|"unknown", units, confirmed_at, expires_at, call_id, quote

audit_log/{id}   who dialled what, when, why (request), guard decisions
```
**Expiry:** blood confirmations go stale after about 2–3 h; ICU beds after about 30 min. Show the age on the map.

### 8.1 Call outcome schema (verifier output)
```json
{
  "facility_id": "...", "call_id": "...",
  "outcome": "confirmed_available | not_available | call_back_later | wrong_number | no_answer | voicemail | refused | unclear",
  "facts": [
    {"field": "units", "value": 3, "quote": "haan, O negative teen unit hai", "line_no": 7, "confirmed": true},
    {"field": "hold_until", "value": "02:00", "quote": "two units, hold till 2 am", "line_no": 11, "confirmed": true},
    {"field": "documents", "value": ["requisition form", "sample"], "quote": "requisition form le aana, sample bhi", "line_no": 13, "confirmed": true}
  ],
  "contact_person": "...", "callback_number": "...", "charges_mentioned": null, "language": "hi"
}
```
**Code checks (ported from AgentHire):** the quote must appear in the transcript line (normalised; allow small ASR fuzz); numbers must match the number said, **including number words** (Hindi: ek/do/teen/chaar/paanch…; Telugu: okati/rendu/moodu/naalugu/aidu…; English). Anything failing → `confirmed: false` → UI shows "not confirmed".

## 9. Guardrails and ethics
- **Dial allow-list:** only licensed facilities from the directory (plus verified Places hospitals for beds); `can_dial` enforces approval, rate limits (e.g. max 1 call per facility per request, cool-down per facility), do-not-call, and a max calls per request.
- **Test mode on by default** (from AgentHire): every real dial goes to the builder's phone; results are labelled "answered by you (test mode)". PIN-locked switch.
- **AI disclosure:** the agent never claims to be human; says it is an AI assistant (decide whether to say so at the start of every call or only when asked; for emergency calls to institutions, disclosing up front is simplest).
- **No price talk / no "red market":** never negotiates or offers money; records charges only if stated.
- **No medical advice:** never suggests compatible substitute groups or components; searches only what the requester (the treating doctor) specified. Optional field "acceptable groups" provided by the requester.
- **A hold is a request:** final issue follows the facility's process (doctor's requisition, cross-match). The UI and SMS say so.
- **Privacy (DPDP Act):** collect minimal patient data (none needed for availability; a name only for a hold, with consent); mask phone numbers in the UI; keep transcripts only as long as needed; consent for SMS.
- **Grounded UI:** no fact without a transcript quote.

## 10. Coordinator console (React) screens
1. **Request:** voice/typed input → parsed chips (group, component, units, area, radius) → confirm.
2. **Live calls:** tiles per facility with status (dialling / ringing / talking / done), live transcript snippet, *Listen live* (from AgentHire).
3. **Results:** ranked list; each fact with its quote; "not confirmed" badges; **Hold here** button.
4. **Map:** pins coloured by status and age (green confirmed, amber unclear, grey not available).
5. **Hand-off:** preview of the SMS; send.
KPIs on top: calls live, confirmed, time to first confirmation.

## 11. Non-functional targets
- First call dialled ≤ 30 s after the request is confirmed.
- First confirmation target ≤ 5 min (demo: about 90 s).
- 6 concurrent calls in the prototype (bounded by SIP lines/LiveKit capacity).
- All events streamed to the console (SSE, as in AgentHire).

## 12. Cost (from the deck; indicative)
- **Prototype within $100 credit:** Gemini Live $45 · structured output + grounding $15 · Cloud Run/Firestore/Pub/Sub/BigQuery $15 · Places $10 · buffer $15. Telephony (Twilio test numbers) billed separately.
- **Pilot:** ≈ ₹30–50 per emergency search (about 10 calls × about 1.5 min, AI + telephony). Basis: Gemini Live from about $0.005/min audio in and $0.018/min audio out (third-party summary, Oct 2026) plus Indian call tariffs. **Re-check official pricing.**

## 13. Extensions (future)
Oxygen cylinders, ventilators, dialysis slots, platelets/SDP donor mobilisation (call registered voluntary donors with consent), organ-transplant coordination; WhatsApp/voice-note entry; state blood council data feed; BigQuery shortage forecasting by group and district.
