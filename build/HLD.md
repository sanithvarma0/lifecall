# LifeCall: HLD (high-level design)

_Status: v1, agreed 4 Dec 2026. Inputs: `SCOPE.md`, `TECH_STACK.md`, `DATA_SOURCES.md`, design doc `../docs/04_lifecall_solution_design.md`._

## 1. What the system does
A coordinator asks for blood by voice or text. LifeCall:
1. finds licensed blood centres near the patient (from live e-RaktKosh data);
2. phones 6 of them **at the same time** in Telugu, Hindi or English;
3. keeps only the answers it can prove from the call transcript;
4. ranks them;
5. calls back the chosen centre to request a hold;
6. texts the address and document checklist.

**Test mode is on throughout:**
- Real calls ring only the builder's phone.
- The other calls are answered by simulated blood banks.
- Every answer is labelled with who gave it.

## 2. Context
```
                ┌──────────────── Coordinator (browser) ────────────────┐
                │  React console: request · call tiles · results · map  │
                └──────────────┬────────────────────────▲───────────────┘
                     HTTPS REST│                        │SSE (events)
┌──────────────────────────────▼────────────────────────┴──────────────────────────────┐
│ Back end (FastAPI, one process on the VM)                                            │
│  ADK coordinator agent ─ tools ─ guards (can_dial, can_message) ─ verifier           │
│  source adapters (e-RaktKosh, Eka, Places) ─ event bus ─ Firestore client            │
└───┬───────────────┬───────────────┬───────────────┬───────────────┬──────────────────┘
    │ rooms, dispatch,│ Gemini (Vertex)│ Places / e-RaktKosh│ Twilio SMS   │ Firestore
    │ SIP dial        │                │ / Eka              │              │
┌───▼──────────── LiveKit Cloud ─────────────┐
│ one room per call                          │◄── Twilio SIP trunk ── builder's phone (real calls)
│  ├ caller agent    (lifecall-caller)       │
│  └ facility agent  (lifecall-facility)     │    only in simulated calls
└───▲───────────────────────▲────────────────┘
    │ jobs                  │ jobs
┌───┴── Caller worker ──┐ ┌─┴── Facility worker ──┐
│ conversation engine   │ │ Gemini Live persona   │
│ (call types + style)  │ │ (simulated blood bank)│
│ POST /events → back end│ │ no access to our data │
└───────────────────────┘ └───────────────────────┘
```

## 3. Components and what each owns
| Component | Owns | Never does |
|---|---|---|
| **Console** (React, Vite, zustand, Leaflet) | Recording the request; confirmation; live tiles, transcript, results, map, KPIs; Hold button; test-mode switch (PIN) | Talks to Firestore or LiveKit directly (only Listen-live gets a listen-only token) |
| **Back end** (FastAPI) | REST API, SSE stream, the ADK agent, every tool, the guards, the source adapters, the verifier, every Firestore write, SMS | Holds a conversation |
| **ADK coordinator agent** (Gemini 3.8 Flash) | The order of steps for a request, and the final summary | Dials or texts anyone except through tools; invents a fact |
| **Caller worker** (`lifecall-caller`) | One LiveKit job per call: runs the conversation engine (call types `blood_bank_availability`, `hold_request`), with turn-taking, language following and live tools (`record_fact`, `set_outcome`, `end_conversation`) | Decides whom to call; writes to the DB (it posts events to the back end) |
| **Facility worker** (`lifecall-facility`) | Plays one simulated blood bank per job, using Gemini Live and a persona the back end passes in | Sees any LifeCall data beyond its persona; its own transcript is never used as evidence |
| **Verifier** (back end) | After a call: Gemini structured output turns the transcript into an outcome; code checks each quote and number against the transcript | Lets an unquoted fact through (it becomes "not confirmed") |

**Layer rules (carried over from AgentHire):**
- The back end decides and the workers only converse.
- Only the back end dials or texts.
- Every event passes through the back end.

## 4. Main flow: one blood request
```
Coordinator        Console            Back end + ADK agent              Workers / LiveKit
    │ speaks          │                       │                                  │
    │────────────────►│ audio ───────────────►│ Gemini Flash (audio in,          │
    │                 │◄── chips + read-back ─│   schema out) → parsed request   │
    │ confirms ──────►│──────────────────────►│ ADK: find_facilities(5 km)       │
    │                 │                       │      fetch_stock_hints           │
    │                 │◄── ranked list (SSE) ─│      rank_facilities             │
    │                 │                       │      place_calls_batch(6) ──────►│ 6 rooms, in parallel
    │                 │◄── tiles, transcript ─│◄── events (status, lines, facts)─│
    │                 │                       │ per call end: verifier → outcome │
    │                 │◄── results + pins ────│      wait_for_results            │
    │                 │◄── summary ───────────│ ADK writes the ranked summary    │
    │ clicks Hold ───►│──────────────────────►│ request_hold ───────────────────►│ hold call
    │                 │◄── hold verified ─────│ notify_requester → can_message → SMS
```

**Step by step:**
1. **Request.**
   - The console records audio, or takes typed text.
   - Gemini 3.8 Flash receives the audio with a response schema, so one call transcribes it and extracts group, component, units, location and urgency.
   - The console shows these as chips and reads them back.
   - **Nothing is called until the coordinator confirms.**
2. **Find.**
   - The ADK agent calls `find_facilities`, which searches Firestore `facilities` (live from e-RaktKosh, geocoded) within 5 km. A facility is left out if it is inactive, not geocoded, or do-not-call.
3. **Hint and rank.**
   - `fetch_stock_hints` gets e-RaktKosh stock (or Eka) for the group and component.
   - `rank_facilities` scores each facility on:
     - distance
     - component capability
     - 24x7 service
     - the portal hint, weighted by its age
     - our own recent confirmations
4. **Call.**
   - `place_calls_batch(6)` takes the top 6.
   - For each, the back end refreshes the contact (Places), checks `can_dial()`, and starts the call (§5).
5. **Watch.** The tiles show status and the running transcript. The console also shows each ADK tool step, so the judges can see the agent working.
6. **Verify.** When a call ends, the verifier writes its outcome:
   - `confirmed`
   - `not_confirmed`
   - `no_stock`
   - `no_answer`
   - `failed`

   Confirmed facts go to `availability` (expires in 2–3 h), and the map pin updates.
7. **Collect.** `wait_for_results` returns at the first of:
   - every call in the batch has ended and been verified;
   - 2 confirmations, once the calls still running have finished (the **stop rule**, §6);
   - a 6-minute timeout.
8. **Summarise.** The ADK agent writes a short ranked summary. Every fact in it comes from a verified outcome, and the console shows the facts with their quotes.
9. **Hold and notify.**
   - The coordinator picks a facility, and `request_hold` places a `hold_request` call.
   - Once the hold is verified, `notify_requester` sends an SMS through `can_message()`. The SMS has the facility name, address, map link, hold-until time and document checklist.

## 5. Call lifecycle

### 5.1 Two kinds of call
| | Real call (1 per batch) | Simulated call (the other 5) |
|---|---|---|
| Who answers | The builder, on `DEMO_ROUTE_PHONE`, speaking as the top-ranked facility | A `lifecall-facility` agent (Gemini Live) with a persona |
| How it connects | Room → dispatch caller → wait for the caller to join → `create_sip_participant` to the builder's phone (Twilio, Singapore edge) | Room → dispatch caller → dispatch facility agent with the persona in the job metadata |
| Label in the console | "Answered by builder (test mode)" | "Simulated answer, based on e-RaktKosh stock at HH:MM" |
| Evidence | The caller's transcript | The caller's transcript (what the caller heard), not the persona's |

**Persona** (built by the back end when the call is placed):
- the facility's real name and area (from e-RaktKosh);
- its live stock for the requested group and component, with the time of the portal's update;
- one **behaviour** from a fixed list, assigned per batch so a demo shows variety:
  - answers as the portal says
  - has none (the portal is out of date)
  - has 1 unit and needs a requisition form
  - doesn't answer
  - starts in Telugu, then switches to Hindi
- its language.

### 5.2 Call states
```
queued → dialling → ringing → in_progress → ended ─► verifying → verified
                       └─► no_answer / busy / failed ─────────────┘
```
- A call with no answer is retried once, but only if fewer than 2 facilities have confirmed.
- Every state change is an event.

## 6. Batch rules
- **Batch size:** 6 calls, all started together. The target is that all 6 start within 30 s of confirmation.
- **Stop rule:** once 2 facilities confirm, **no new calls start** (no retries, no widening). Calls already running **finish naturally**. Extra confirmations give more choice.
- **Widening** (stretch goal): if fewer than 2 confirm, call the next batch within 10 km, then 20 km.
- **Limits:**
  - at most 1 call per facility per request, plus the single retry
  - a cool-down per facility
  - a maximum number of calls per request

  All of these are enforced in `can_dial()`.

## 7. Event stream
- The workers `POST /events` to the back end with an internal token. The back end:
  1. appends each event to Firestore `events`;
  2. pushes it on the in-process bus;
  3. streams it to the console over SSE.

  The console reconnects with `Last-Event-ID`.
- **Event types:**
  - `request.updated`
  - `agent.step` (each ADK tool call)
  - `call.status`
  - `call.line` (a transcript line)
  - `call.fact` (a fact recorded live)
  - `call.outcome` (after verification)
  - `ranking.updated`
  - `map.pin`
  - `hold.status`
  - `sms.sent`
  - `mode.changed`

## 8. Safety boundaries (where code, not the model, decides)
| Boundary | Enforced by |
|---|---|
| Who can be dialled: the allow-list from e-RaktKosh; test mode reroutes everything to `DEMO_ROUTE_PHONE`; per-request and per-facility limits | `can_dial()`, called only by `place_calls_batch` and `request_hold` |
| Who can be texted: test mode allows only `ALLOWED_NUMBERS` | `can_message()`, called only by `notify_requester` |
| No fact without a transcript quote; numbers checked, including Hindi/Telugu number words | The verifier's code checks; live `record_fact` refuses quotes that weren't said |
| A call can't end before its outcome is known | `end_conversation` refuses |
| Test mode can't be switched off casually | PIN-locked switch; the console shows the mode at all times |
| The agent never claims to be human (it says it's an AI when asked), never negotiates price, never gives medical advice or suggests a substitute group/component | Call-type requirements, plus text evals |
| Portal stock is never shown as an answer | The console renders S2/S4 only as a grey "portal hint" |

## 9. Failure handling
| Failure | Behaviour |
|---|---|
| e-RaktKosh unreachable | Use the last good directory or stock in Firestore and show its age; rank without stock hints if there's none |
| Places fails | Use the e-RaktKosh phone and the stored lat/lng |
| A call fails to connect | `failed`, one retry (subject to the stop rule) |
| The worker restarts mid-call | That call becomes `failed`; the batch carries on. Never restart the worker during a demo |
| Verifier JSON is invalid | One retry; if it still fails, `not_confirmed` with the reason |
| The ADK agent stalls or skips a step | A tool-step timeout. Evals cover the full tool sequence. The console shows the steps, so a stall is visible |
| Gemini Live persona errors | That simulated call becomes `failed`; the others continue |

## 10. Decisions taken here
- The ADK agent drives the flow; code guards sit inside the tools.
- Stop rule: start nothing new after 2 confirmations, and let running calls finish.
- In each batch, 1 call goes to the builder's phone and 5 go to simulated blood banks. Personas are seeded from live e-RaktKosh stock, with a set behaviour, and labelled.
- The request is parsed by Gemini Flash directly from audio, with a schema (no separate speech-to-text).
- Two workers with separate agent names: `lifecall-caller` and `lifecall-facility`.

## 11. Open items
- Day-1 voice test: which set-up the caller agent uses (TECH_STACK §3).
- Whether LiveKit supports dispatching a second agent into a room and having the caller wait for a non-SIP participant.
- LiveKit Cloud's limit on concurrent agent sessions (about 11 needed).
- Whether Eka replaces e-RaktKosh stock (DATA_SOURCES §7).
