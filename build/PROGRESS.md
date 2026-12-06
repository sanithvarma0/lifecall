# LifeCall: Progress

_Updated at the end of each build block, alongside `DECISIONS.md`. The plan is `BUILD_PLAN.md`; the details behind each item are in `DECISIONS.md`. Item IDs (F1.2, S3.1, …) are for referring to rows in chat._

**Last updated:** Sun 6 Dec 2026, 15:50 IST (U4.9 judge test modes, live; my_phone tested) · **Latest commit:** "Judges can ring their own phone or real blood banks (U4.9)" (`ec978be`) · **Tests:** 360 backend + 17 web passing; regression 14 scenarios (new: no_number); 13/14 on the last full run, then `available`, `hold_offered`, `no_number` 4 runs each, 12/12; flaky by wording only (`hold_offered`, `condition`, `bad_line`); `evals/live_probe.py` for Gemini Live without a phone

**Status key:** ✅ done · ▶️ next · 🟡 partly done · ⬜ not started · ⏸️ alternative, built only if needed · ✂️ cut · ❓ waiting on the builder

## Now
- ▶️ **Next item:** none for the build: **submitted 6 Dec, 16:47 IST** (confirmation email from Hack2skill). Prototype evaluation runs 7–13 Dec: keep the site up and idle (no restarts while judges may be on it). Optional: U5.2 `demo-final` tag and disk snapshot
- **Friday is done** apart from F2.6 (copied with the blocks that need it)
- **Waiting on the builder:** `TEST_MODE_PIN` (L2); VM deploy key (L3)

## Counts
| Day | Items | ✅ | 🟡 | ▶️ / ⬜ | ⏸️ | ❓ | ✂️ |
|---|---|---|---|---|---|---|---|
| Friday | 36 | 34 | 0 | 1 | 1 | 0 | 0 |
| Saturday | 40 | 23 | 5 | 12 | 0 | 0 | 0 |
| Sunday | 29 | 5 | 1 | 22 | 0 | 1 | 0 |
| Loose ends | 7 | 3 | 0 | 2 | 0 | 2 | 0 |

## Milestones
| | Milestone | Status | What's left |
|---|---|---|---|
| M1 | Text conversation + live data | ✅ | — |
| M2 | One verified real call | ✅ | — (verified on all 7 real calls) |
| M3 | Parallel calls, agent-driven (dev: 1 real + 1 simulated; demo: 1 real, then 2) | ✅ | Agent-driven batch verified (r_1205-084208-a572, 2 simulated); real + simulated batch verified in S2 |
| M4 | Console | ✅ | Live run r_1205-091708-4878 watched end to end in the browser (Listen live not built) |
| M5 | Hold + SMS | ✅ | Works end to end with a simulated blood bank; real SMS delivered to the builder's phone; real hold call run (S6.7) |
| M6 | Deployed | 🟡 | Public on the VM's sslip.io address (U1.8; link shared with judges only). Smoke tests ✅ (U2). Left: U5 rehearsals; U1.6, U1.9–U1.11 |
| M7 | Submitted | ✅ | 6 Dec 16:47 IST (module closed 23:59). Form: challenge, brief (951 chars), site URL, repo, Drive video, LinkedIn post, deck PDF |

---

## Friday 4 Dec

### F1 Accounts ✅
| # | Item | Status | Notes |
|---|---|---|---|
| F1.1 | Check the hackathon credit | ✅ | ₹9,244 until 1 Jan 2027, plus ₹28,569 welcome credit |
| F1.2 | Create the project and link billing | ✅ | `lifecall-hack-0412` |
| F1.3 | Enable the APIs | ✅ | |
| F1.4 | Budget alert | ✅ | "LifeCall" ₹9,244, alerts at 50% and 80% |
| F1.5 | Firestore with TTLs | ✅ | asia-south1, TTL on `expire_at` |
| F1.6 | Service account and roles | ✅ | `lifecall-vm@…`, 6 roles |
| F1.7 | Read the Terms on code reuse | ✅ | Reuse allowed with rights; no employer code or data |

### F2 Repo skeleton 🟡
| # | Item | Status | Notes |
|---|---|---|---|
| F2.1 | Private GitHub repo | ✅ | `sanithvarma0/lifecall` |
| F2.2 | Engine from AgentHire: `voice/engine/*`, `text_mode.py`, `worker.py`, style files, `text_match.py`, `settings.py` | ✅ | |
| F2.3 | `setup_phone.py` from SevaMitra | ✅ | Plus `check_phone.py` (read-only check) |
| F2.4 | `pyproject.toml`, `.env.example`, `config.yaml` | ✅ | |
| F2.5 | README section "What came from earlier work" | ✅ | Extend it as more modules are copied |
| F2.6 | Remaining AgentHire modules: `calls.py`, `guardrails.py`, `events.py`, `mode.py`, `messages.py` | ⬜ | Copied in the block that first needs each: guardrails + calls in S2, events + mode in S4, messages in S6 |

### F3 Gemini model layer ✅
| # | Item | Status | Notes |
|---|---|---|---|
| F3.1 | `backend/llm.py`: streamed text, function calling, structured output on Vertex | ✅ | Thought signatures kept in history |
| F3.2 | Text conversation moved to Gemini | ✅ | `thinking_level: LOW` |
| F3.3 | `kinds.yaml`: `blood_bank_availability`, `hold_request` | ✅ | Rules tuned on the real calls |
| F3.4 | Text-mode runs in te/hi/en with a Gemini persona | ✅ | `evals/quick.py`, `evals/latency.py` |

### F4 Live data ✅
| # | Item | Status | Notes |
|---|---|---|---|
| F4.1 | `sources/eraktkosh.py`: directory and stock | ✅ | Fixtures for district 902 |
| F4.2 | `sources/places.py`: geocoding and contact details | ✅ | Only `place_id` and lat/lng stored |
| F4.3 | `jobs/refresh.py` and `store.py` | ✅ | Safe to repeat |
| F4.4 | Load the facilities | ✅ | 157 centres (142 with a valid phone) |
| F4.5 | Geocode them | ✅ | 134 matched, 16 weak, 7 unmatched (L1) |

### F5 Voice test 🟡
| # | Item | Status | Notes |
|---|---|---|---|
| F5.1 | `setup_phone.py --check`; Twilio India voice permission | ✅ | Existing trunk reused |
| F5.2 | Worker with `VOICE_MODE=live` (Gemini 3.8 Live) | ✅ | Runs on the VM |
| F5.3 | `call_me.py` to the builder's phone | ✅ | Test mode only |
| F5.4 | Real calls: Telugu and Hindi | ✅ | 4 Telugu + 3 Hindi; median 0.42–0.48 s from the VM; 13 fixes, each with a test |
| F5.5 | Worker with `VOICE_MODE=cascade` (A1): transcribe-live → 3.8 Flash → Chirp 3 HD | ⏸️ | Kept as the alternative, not built. Build it only if Gemini Live fails the noisy-line call (F5.7) or a later test |
| F5.6 | Pick the set-up and log it in DECISIONS | ✅ | Gemini Live (B) is primary; cascade (A1) is the alternative |
| F5.7 | Noisy-line calls A (filter off) and B (BVCTelephony on) | ✅ | Both right and verified, median 0.42 s each. Builder's view of the audio pending (L6) |
| F5.8 | Telugu voice | ✅ | Sulafat |
| F5.9 | Confirm the "nothing said after goodbye" fix on a call | ✅ | Call A log: "Cut a speech created after the goodbye" |

### F6 Verifier ✅
| # | Item | Status | Notes |
|---|---|---|---|
| F6.1 | `backend/verifier.py`: transcript → `CallOutcome` (Gemini structured output, thinking MEDIUM) | ✅ | Each fact's check type and each outcome's backing fact come from `kinds.yaml` |
| F6.2 | Quote check: each fact's quote is in the other side's cited line | ✅ | The agent's own lines never count |
| F6.3 | Number, time and yes/no checks, incl. Hindi and Telugu number words | ✅ | Words in `backend/lang/numbers.yaml` and `negation.yaml`, not code |
| F6.4 | Unit tests | ✅ | 180 cases: every number spelling, negation, grounding of real-call lines |
| F6.5 | Run it on the 7 real-call logs | ✅ | 7/7 right; corrected the first Hindi call (live: not available → available) and recovered call 1's lost fact. `scripts/verify_calls.py` |

---

## Saturday 5 Dec

### S1 Simulated blood banks 🟡
| # | Item | Status | Notes |
|---|---|---|---|
| S1.1 | `persona.py` with 6 behaviours | ✅ | `backend/persona.py`; behaviours, names, documents and defaults are data in `voice/personas.yaml` |
| S1.2 | `voice/facility_worker.py`: Gemini Live persona as the "facility" | ✅ | Running on the VM as `lifecall-facility` (health port 8082); voices Kore/Charon by persona gender; no tools, transcript not saved |
| S1.3 | Hospital background noise in personas | ⬜ | On the cut list (#4) |
| S1.4 | `calls.dispatch_facility()` | ✅ | `backend/calls.py`; `no_answer` dispatches nothing. The caller now accepts an agent as the other side |
| S1.5 | One simulated call end to end | ✅ | `1204-170259-3f7a` (as_portal, te): available, 3 units, hold 2 h, documents; all 5 verified; median 0.52 s. `scripts/simulate_call.py` |
| S1.6 | Label simulated answers as simulated everywhere | 🟡 | Call logs carry `simulated` and `behaviour`; console labels come with S5 |

### S2 Parallel calls
| # | Item | Status | Notes |
|---|---|---|---|
| S2.1 | `batch.py`: one task per call, call states | ✅ | `backend/batch.py`; states in Firestore `calls`; verified outcome stored on each call |
| S2.2 | Stop rule (2 confirmations) and no-answer retry | ✅ | Retry once after no answer / busy (SIP 486/480/408/487 read from LiveKit's error) |
| S2.3 | `can_dial` limits (allow-list, rate, cool-down, do-not-call, max per request) | ✅ | `backend/guardrails.py`: allow-list, do-not-call, test mode required (never dials a facility), max per request, 1 call + 1 retry per facility, a free test phone per real call; every decision in `audit_log`. Cool-down: ranking leaves out a centre that said no in the last 30 min |
| S2.4 | `facilities.find / rank / build_batch` with a fresh Places contact | ✅ | `backend/facilities.py`; weights in `config.yaml ranking`. Live run: 9 centres within 5 km of Gachibowli, e-RaktKosh stock matched to 4. Widening not built (stretch) |
| S2.5 | 1 real + 1 simulated call at once from a script | ✅ | `scripts/run_batch.py`. 0 real + 1 simulated run: request r_1205-071719-5690, Medicover, verified available 5 units. Then r_1205-072954-95d0: real (builder as Medicover) + simulated (KIMS) at once, both verified; three faults found and fixed |
| S2.6 | Check LiveKit and Gemini Live concurrency | ✅ | 5 Dec: 2, 3 and 5 simulated calls at once (4, 6, 10 agent sessions) all completed on the free LiveKit plan with self-hosted workers. Latency rose at 5 (one call 4.9 s median); VM load about 3 on 4 vCPU. Fixed on the way: rooms closed at 60 s in simulated calls |

### S3 ADK agent + intake → M3
| # | Item | Status | Notes |
|---|---|---|---|
| S3.1 | `agent/coordinator.py` (ADK) | ✅ | `LlmAgent` on Gemini 3.8 Flash (Vertex, global), Runner + InMemorySessionService; instruction as requirements |
| S3.2 | The 7 tools | ✅ | `agent/tools.py`: find_facilities, fetch_stock_hints, rank_facilities, place_calls_batch, wait_for_results, request_hold, notify_requester; the map is not a tool (LLD 6) |
| S3.3 | `agent.step` events | ✅ | Before/after tool callbacks; printed now, to the console with S4 |
| S3.4 | `intake.py`: voice request → `ParsedRequest` | ✅ | `backend/intake.py`: text or audio straight to Gemini (structured output), code checks, Places geocoding; missing fields listed, never guessed (e.g. "platelets" without SDP/RDP) |
| S3.5 | Go/no-go at hour 8: fixed tool order if M3 isn't reached | ✅ | Not needed: the agent ran the tools in order on its own |

### S4 API + SSE
| # | Item | Status | Notes |
|---|---|---|---|
| S4.1 | Endpoints (LLD §10) | ✅ | `backend/api.py` + `backend/main.py`: parse (voice or text), confirm → agent run, snapshot, facilities for the map, PIN-locked mode, health. Hold (S6) and Listen live (S5) later. Running on the VM as `lifecall-api` (127.0.0.1:8000) |
| S4.2 | Events in Firestore | ✅ | `events/{request}/items/{seq}` with TTL; workers post call.line / call.fact to `/internal/events` (token) |
| S4.3 | SSE with replay | ✅ | Ported AgentHire's bus: replay from Last-Event-ID / ?after, gap fill, 15 s heartbeat. Live run r_1205-085248-9bf9: 44 events in order |

### S5 Console → M4
| # | Item | Status | Notes |
|---|---|---|---|
| S5.1 | Request screen: record, chips, read-back, language, confirm | ✅ | Voice (webm to Gemini) or text; missing fields highlighted; nothing called before Confirm |
| S5.2 | Call tiles: status, transcript, labels | ✅ | Live transcript and facts from the workers; "Answered by builder (test mode)" / "Simulated blood bank · behaviour" |
| S5.3 | Listen live | ⬜ | On the cut list (#3) |
| S5.4 | Results: facts with quotes, "not confirmed", grey portal hint | ✅ | Summary panel says whether the agent wrote it or code rebuilt it |
| S5.5 | Leaflet map | ✅ | Ring, ranked numbers, amber while called, green/red verified, dashed = simulated |
| S5.6 | KPIs | ✅ | Calls live, confirmed, time to first confirmation |
| S5.7 | TEST MODE ON banner and PIN-locked switch | ✅ | Banner always visible; switch stays locked until TEST_MODE_PIN is set (L2) |

### S6 Hold + SMS → M5
| # | Item | Status | Notes |
|---|---|---|---|
| S6.1 | `hold_request` call type | ✅ | Used on simulated calls; `can_dial` counts each kind of call on its own; simulated hold behaviours `hold_agrees` / `hold_refuses`. The availability call is now an enquiry only: available, units, documents; it never asks about holds (builder, after real call r_1205-175132-8701) |
| S6.2 | `POST /hold` approval | ✅ | `POST /api/requests/{id}/hold`: centre must have confirmed on a call; patient's name only with consent; family's number only if shared; resumes the same ADK session |
| S6.3 | `request_hold` tool | ✅ | Refuses without approval; same mode as the earlier call; retried once on no answer; `hold.status` events |
| S6.4 | `notify_requester` + `can_message` | ✅ | SMS text built in code from verified facts; test mode only, builder's phone only, 2 per request, audited. Sending switched on 5 Dec for the first test SMS, off again 6 Dec for the public console (`messages.sms_enabled: false`): the SMS is a console preview. Wording simplified after the first real SMS: "For your request: … kept aside for <patient> at <centre> … Give this name at the counter." |
| S6.5 | Twilio India SMS permission | ✅ | 5 Dec, with the builder's OK: r_1205-122301-0b55 sent one SMS from the US Twilio number to the builder's phone; Twilio status `delivered`, 3 segments (the map link makes it long). DLT did not block it |
| S6.6 | Hand-off screen with SMS preview | ✅ | Results panel: Request a hold → form (name + consent, phone + share, send without hold) → hold status, hold call tile, SMS card |
| S6.7 | A real hold call to the builder | ✅ | Call review (6 Dec, 00:30): every call left the phone connected in silence ~14 s after the goodbye; fixed (line closed first): 1.5–2.0 s on the VM. Closing line: rule and style examples, plus code: if the closing line has no goodbye word (`backend/lang/goodbye.yaml`), one goodbye is asked for before hanging up. Next 4 simulated calls all closed "…thanks. ఉంటానండి." by themselves; the safety net has not yet fired on a live call. Units quoted "5 units" now match "ఫైవ్ యూనిట్స్" / "5 యూనిట్స్" (`backend/lang/loanwords.yaml`). Earlier: two real availability calls to the builder (5 Dec): r_1205-174714-f8d4 Omega, not available, verified; r_1205-175132-8701 Medicover, available 2 units, verified. That call asked the bank to keep units aside and re-asked availability, so the availability call became enquiry-only before the hold call was tried. Hold call itself still to run. Real call c_1205-184005-f26a (6 Dec): the bank said only "ఉన్నాయండి"; the agent recorded units = 2 from it, was told every fact was found, and said goodbye over the bank's answer to its own question. Fixed: record_fact runs the verifier's value check (`backend/fact_check.py`), a question counts as answered only when their words are transcribed, and the all-found note says to wait for an answer. New simulated bank `short_answers`; 3 simulated calls on the VM with it, all asked how many, waited through "ఒక్క నిమిషం" and the documents answer, hung up 1.4–1.9 s after the goodbye. Real availability call c_1205-192711-6423 (r_1205-192604-4f45, 6 Dec 00:57 IST): verified available, 2 units, documents; recorded units only after "2 units"; enquiry-only; goodbye then hang-up 1.5 s. One fault, noted as L8. Real hold call c_1205-193642-1623 (builder on speakerphone): opened twice, then 40 s of silence from the agent while the builder talked; the session close then hung 2 min; the verifier said "declined" and the summary "did not agree to keep the units aside". Fixed: no-fact outcomes (call back later, wrong number, declined) need their quoted words or become unclear (re-run: no_answer); the coordinator never says "refused" without hold_refused/declined; the worker closes the call itself (8 s limit) when the other side hangs up; a no-reply guard asks once for a reply after 6 s and ends the call if none comes; speech starts, cuts and both sides' turn changes are now in the call log. 3 simulated calls after: no false no-reply asks, call_back_later verified with its quote. Rerun at the ear (r_1205-195309-3ae2, 6 Dec 01:23 IST): availability call c_1205-195323-5878 verified available + documents; the new value check refused units = 2 from "ఉన్నాయి అండి" live and the agent asked how many ("మీకు కావలసినంత ఉన్నాయి": units stay not confirmed); second opening cut; one fault: a closing line without end_conversation, then the no-reply guard drew a second goodbye, fixed (a goodbye line with the outcome set now hangs up after 3 s of quiet). Hold call c_1205-195729-821b: one opening, replies 0.3–0.4 s, single goodbye, hang-up 1.2 s; the builder answered with a condition ("reserve once they come and submit"), the live agent set hold_confirmed, the verifier made it unclear, no SMS; the summary said there was no clear answer. Conditional holds noted as L9 |

### S7 Cost and latency
| # | Item | Status | Notes |
|---|---|---|---|
| S7.1 | Usage events: call minutes, Gemini tokens, Live audio minutes, SMS | ⬜ | |
| S7.2 | Prices in `config.yaml` | ⬜ | All `null` today |
| S7.3 | Cost-per-search panel | ⬜ | On the cut list (#5): keep a README table instead |
| S7.4 | Per-call latency (median, p90) in the console | 🟡 | Pipeline latency cut first (5 Dec): verifier 53 s → 4–9 s, calls dialling at 12.5 s, first confirmation 1:44. Per-turn latency panel still to show |

### S8 Evals
| # | Item | Status | Notes |
|---|---|---|---|
| S8.1 | Scenarios: 6 behaviours × te/hi/en | 🟡 | 6 Dec: 14 scenarios, 13/14 on a full run (`bad_line` flaky: passed 2 re-runs). Earlier: `evals/regression.py`: 11 scenarios (8 availability, 1 hold offered, 2 hold calls), Gemini-judged checks; hold scenarios use the live worker's own `call_record` |
| S8.2 | Checks: no price talk, never claims to be human, says AI when asked, facts verified | ⬜ | |
| S8.3 | Fix failures | ⬜ | |

---

## Sunday 6 Dec

### U1 Deploy (started early)
| # | Item | Status | Notes |
|---|---|---|---|
| U1.1 | VM, static IP, SSH via IAP only | ✅ | `lifecall-vm`, e2-standard-4, asia-south1-a |
| U1.2 | Secrets in Secret Manager | ✅ | `push_secrets.py`; loaded into tmpfs by `load_secrets.py` |
| U1.3 | `lifecall-secrets` service | ✅ | |
| U1.4 | `lifecall-caller` service | ✅ | Registers as `lifecall-caller` in LiveKit India South |
| U1.5 | Ops Agent | ✅ | Installed; logs in Cloud Logging not yet checked |
| U1.6 | Code moved through git with a read-only deploy key | ❓ | Needs L3; the VM runs from copied files for now |
| U1.7 | `lifecall-api` and `lifecall-facility` services | ✅ | Both running on the VM (API on 127.0.0.1:8000, facility worker health on 8082) |
| U1.8 | Caddy + HTTPS on sslip.io, web firewall rule | ✅ | Live on the VM's sslip.io address (6 Dec, 01:55 IST; link kept out of the repo). `deploy/Caddyfile` + `deploy/install_caddy.sh`; Let's Encrypt certificate; http → https; `/internal/*` 403; SSE through Caddy; console built on the laptop and served from `/var/www/lifecall` (Caddy cannot read the app user's home, which holds call transcripts). Firewall rule `lifecall-web` (tcp 80/443). Open site, no login (builder) |
| U1.9 | Seed data on the VM | ⬜ | |
| U1.10 | `deploy.ps1` / `deploy_remote.sh` | ⬜ | |
| U1.11 | Places key restricted to the VM's IP | ⬜ | |

### U2 Smoke tests
| # | Item | Status | Notes |
|---|---|---|---|
| U2.1 | Smoke test (DEPLOYMENT §11), first run | ✅ | Public URL, simulated only: r_1205-201651-cd09 (te, B+ Kukatpally): health, TEST MODE banner, quick evals te/hi/en, 2 calls verified, first confirmation 1:56, hold approved in the console, hold call `hold_confirmed` (3 units, 2 hours), SMS sent to the builder's phone. VM journal: only LiveKit teardown warnings. Found: summary said "confirmed 0 units available" and listed facts never asked as "not confirmed" |
| U2.2 | Fix what fails | ✅ | Coordinator summary rule: name only confirmed facts; "none in stock" instead of "0 units". Number words: "zero" in hi/te/en (`backend/lang/numbers.yaml`), found on run 2. 334 tests pass |
| U2.3 | Smoke test, second run | ✅ | r_1205-202630-924a (hi, O+ Ameerpet): summary "confirmed none in stock", no padding. Its "ज़ीरो यूनिट्स" units was not confirmed; after the zero fix the verifier re-run on the VM confirms units 0 |

### U3 Agent Engine (first on the cut list)
| # | Item | Status | Notes |
|---|---|---|---|
| U3.1 | Deploy the ADK coordinator to Vertex AI Agent Engine | ⬜ | |
| U3.2 | Tools call the back end's internal API | ⬜ | |
| U3.3 | `AGENT_RUNTIME=agent_engine`; rerun one smoke request | ⬜ | Keep the local runner if not working within 1.5 h |

### U4 Safeguards
| # | Item | Status | Notes |
|---|---|---|---|
| U4.1 | Safeguards screen in the console | ✅ | "Safeguards" button in the top bar opens it: test mode, who may be called, AI disclosure (with a real line from a simulated call), grounded answers, holds, consent and privacy, data retention, and the latest audit-log decisions. Numbers come live from `GET /api/safeguards` (config, allow-list of 157, Firestore TTL days), not written into the page; the audit list shows no phone numbers. Call-log files on the VM now expire after 7 days (`deploy/lifecall-tmpfiles.conf`). Checked on the public URL, 6 Dec ~03:00 IST |
| U4.2 | README section: consent, AI disclosure, test mode, dial allow-list, holds, data retention | ✅ | README "Safeguards", matching the console screen |
| U4.3 | Console redesign: "Liquid Glass + Bento" | ✅ | Builder chose it after a critique scored the AgentHire-style console 23/40. Dark dimmed map as the ground, dark glass rails, answers as a bento of centre tiles with the blood bank's words first; neon only for status; each tile's number matches its pin; Go here card (address, Open in Maps, what to bring, proof) leads once units are kept aside, first on a phone. Brief `.impeccable/surfaces/web-src-app-tsx.md`, system `DESIGN.md` + `.impeccable/design.json`. Independent review: fix (8 findings) → all resolved → ship. Detector 0, web tests 9/9. Deployed web-only to the public URL, 6 Dec ~04:40 IST, checked at 1440×900 and 390×844. Not built (backend limits): stop calling, a second hold after a failed one |
| U4.4 | Where to search comes from the device's location | ✅ | Builder's call (6 Dec): speaking or typing is for the need only. The page asks for the location when it opens; a card above Confirm shows "Near Gachibowli · from your device's location, within about 40 m" with Edit (typed area, found by `GET /api/locate?q=`, no model call). A place named in the request takes over ("Use my location instead" goes back). Location off or not found: the card opens the area box. More than 60 km from Hyderabad: "You're about 500 km from Hyderabad. This prototype covers Hyderabad only." with "Use Gachibowli for the demo" (labelled a demo location). The browser sends the point rounded to 3 decimals (~100 m); the area name comes from the Geocoding API, only for points inside the region. Geocoding API enabled and added to the `LifeCall Places` key's allowed APIs (builder approved). Checked in headless Chrome with faked locations (Gachibowli, Bengaluru) at 1440×900 and 390×844; detector 0. Backend files + web deployed, API restarted at runs:0, 6 Dec ~11:40 IST |
| U4.5 | Voice intake: LifeCall talks with the requester (Gemini Live in the browser) | ✅ | Builder's call (6 Dec), after the one-shot parse left "AB, two units" as amber dropdowns instead of asking. **Talk to LifeCall** opens a LiveKit room (`POST /api/intake`: room, `lifecall-intake` agent dispatched, 10-min browser token; at most 3 at once across visitors). `voice/intake_worker.py` (new service `lifecall-intake`, health port 8083) runs Gemini Live native audio: greets, asks only for what is missing, one thing at a time, in the language spoken, reads the request back and asks them to tap Confirm; it cannot dial. `update_request` (codes checked in `voice/intake.py`: a group without +/− is refused back to the model) sends each change on the `lifecall.intake` data topic and the chips fill live; transcripts stream on `lk.transcription`. Area from the location card; a place named in the talk is found with `/api/locate?q=`. 5-min cap; ends when the page leaves. Typing still works. LiveKit SDK lazy-loaded (page JS 437 KB). Once the request is complete, Confirm and call sits inside the conversation, under the read-back. Checked on the public URL in headless Chrome with a synthesized English voice as the mic: full request → chips AB+/2/PRBC, read-back, Confirm in view; "AB blood group, two units" → units saved, asked positive or negative. Not yet tried: a real person, Telugu or Hindi speech, a phone browser |
| U4.6 | Voice intake: plain words for the component; no silent "Listening…" | ✅ | Builder's Telugu test (6 Dec, 12:41 IST, `r_1206-071231-5529`: A+ PRBC 2, held at simulated Medicover, SMS preview) worked end to end, but LifeCall asked for the "రక్త భాగం" (a literal "component") and the builder did not understand it. Now: never that word or its translation; ask for packed cells (PRBC), platelets or plasma (FFP) in the English words hospitals use; if they do not know, read it off the doctor's slip or ask the nurse; still never pick one. Live check: "A positive, two units" → "packed cells, whole blood, platelets, or plasma?"; "I don't know" → "check the doctor's slip or ask the nurse for words like PRBC…", chips A+/2 kept. Also: a browser join once took ~30 s and the agent had left at 30 s, leaving "Listening…" to nobody; the agent now waits 60 s, and the console says "LifeCall did not join" if no agent is in the room 15 s after joining. Greeting reworded (no "component"); its live check was blocked by the test harness |
| U4.7 | Less text on every screen (impeccable distill) + the conversation orb | ✅ | Builder: "too much information/text on the screens". Critique of every state at 1440×900 and 390×844, with an independent second read; the same request was restated 3–4 times per state and the proof caption up to 6 times. Now: one summary line for the request (fields only on Edit or a typed gap; no "Heard", no read-back paragraph, PRBC help behind Edit); while talking the heading hides, the typing box hides, the last 3 lines show, and an orb (Thinking Orbs, MIT, vendored) shows Speaking/Thinking/Listening in cyan; one example; location card one line; "What you will see" → one line + example, hidden on phones; tiles drop "In stock: yes" and the "Not confirmed" explanation; Go here puts the call-back quote under "Kept aside"; other centres compact after a hold; agent steps + ranked summary + first-answer time in one "How LifeCall did this"; phone map key only over the bigger map. Phone first screen ~2,100 → ~900 px; phone final ~2,965 → ~2,170 px. Checked: live voice intake on localhost (desktop and phone; Confirm stays in view on the phone; greeting "What blood did the doctor ask for?" confirmed live), a simulated search (r_1206-083234-4666, no hold), the held request r_1206-071231-5529; detector clean; 16 web tests. Deployed to the public URL 6 Dec, 14:10 IST (web only, `index-BWBn6HvO.js`; API and workers not restarted) |
| U4.8 | Voice intake keeps the person's language; no false claims; both sides logged | ✅ | Builder's test (6 Dec, 14:09 IST, `intake-469f6026`): English greeting, Telugu from them, a Telugu reply, then English. The worker logged no words, so it could not be replayed; `evals/intake_probe.py` (Gemini Live with the intake's instructions and tools, lines typed) did not drift in 6 runs, so it is an audio-side drift. Fix, as on calls: code notes the person's language from the script of their words (3+ Telugu/Hindi words, or two lines in a row; back to English only after two whole English sentences), and every `update_request` answer carries `reply_in`; the rules say stay in it for the read-back and goodbye, and English words inside Telugu (units, PRBC, AB positive) are not a switch. The probe also showed false claims ("the 3 units are ready", "your request has been sent", "help will come soon"); now forbidden. The intake log has PERSON (language) / LIFECALL lines and each save. Checked: 3 Telugu + 3 code-mixed probe runs stayed Telugu with no such claims; a Gemini-voiced Telugu clip as the mic on the public URL (`intake-c5d69e4a`): en → te, read-back in Telugu, AB+/PRBC/3. 349 tests. Deployed 14:33 IST (intake worker only) |
| U4.9 | Judge test modes: ring my phone, or real blood banks | 🟡 | Builder's decisions (6 Dec): judges choose in a "Who answers" pop-up (no close button: it ends with a choice, simulated preselected), no PIN (only judges get the link). `my_phone`: the visitor's Indian mobile rings as the top blood bank, 2 simulated alongside (5 a day per number, 15 in all). `real`: up to 3 real blood banks (Places' fresh number, else e-RaktKosh's) on a new call kind, `blood_bank_test_check`: an AI's enquiry, never claiming a patient is waiting, truthful if asked, no hold call (refused in `can_dial`, `request_hold` and the hold API; the button is hidden); at most 3 ringing site-wide, 8 requests a day; a "do not call" answer is saved to the facility. Labels: "Your phone (judge test)", "Real blood bank, called live". Safeguards screen, README, CLAUDE.md updated. Twilio is a full account, India calling on. Checked: 357 tests; deployed 15:45 IST (API, caller, console); a demo request on the new code (r_1206-093231-5708) 3 simulated calls, 2 confirmed; landline refused for my_phone. **my_phone run live** (builder, 6 Dec ~15:55, r_1206-095422-d7d1): their phone rang as Medicover with 2 simulated alongside; 3 facts confirmed from their words; summary said "answered by the judge, on their own phone"; no phone stored with the request. It showed Gemini asking the same question twice right after a tool call (0.4 s apart): fixed with RepeatGuard in voice/worker.py (a speech within 3 s of a question, before they make any sound, is cut); checked on a simulated request (r_1206-100311-9788, 3 calls verified, no cuts needed). Not fixable in code: a late (12 s) transcript of their Hindi line, and one stray non-Indian syllable in a Gemini line. Real-mode text runs (no call): opens as an AI with an enquiry; asked about the patient, says none is waiting; declines and hold offers handled. **Not yet run live:** a real-mode request |

### U5 Rehearse + freeze → M6
| # | Item | Status | Notes |
|---|---|---|---|
| U5.1 | 3 full rehearsals | ⏭️ | Skipped (builder's decision, 6 Dec); the recorded simulated run served as the check |
| U5.2 | `demo-final` tag and disk snapshot | ⬜ | |

### U6 Video
| # | Item | Status | Notes |
|---|---|---|---|
| U6.1 | `DEMO.md` shot list | ✅ | Written for a Ring my phone run; the video was cut from a simulated run instead |
| U6.2 | Record | ✅ | Headless Chrome on the live site, simulated mode; the requester's Telugu lines are a Gemini-made clip fed in as the microphone (captioned) |
| U6.3 | Edit, with English subtitles | ✅ | 1:58, 1080p, captions, English subtitles, Gemini Live voice-over; `demo_video/` (git-ignored) with `edit.py` to re-cut; uploaded to Drive |

### U7 README + LinkedIn
| # | Item | Status | Notes |
|---|---|---|---|
| U7.1 | README: problem, architecture, Gemini usage, data sources, how to run | ✅ | Mermaid architecture diagram; "What changed from the submission" (VM not Cloud Run, ADK in-process not Agent Engine, no Pub/Sub or BigQuery) |
| U7.2 | README: reused / simulated / real parts, safeguards, unit economics, latency, roadmap | ✅ | Reuse table completed (every module that names AgentHire/SevaMitra). Unit economics: an estimate, about $0.90–1.10 per search (6 real calls + hold + SMS) from official prices read on 6 Dec and call sizes measured on the VM (median 48 s); usage logging (S7.1) still not built. Evals section: full regression 13/14, the miss (`bad_line`) passed on 2 re-runs |
| U7.3 | LinkedIn post | ✅ | Posted 6 Dec with the demo video; public |

### U8 Submit → M7
| # | Item | Status | Notes |
|---|---|---|---|
| U8.1 | Form: URL, repo link, video, post | ✅ | Plus a prototype deck: `docs/LifeCall_Prototype_Deck.pdf` (idea deck updated to the build: real screens, as-built architecture, cost, tests) |
| U8.2 | Submit by 20:00 | ✅ | 16:47 IST |

---

## Loose ends
| # | Item | Who | Status | Notes |
|---|---|---|---|---|
| L1 | 7 centres without a Places match | Claude | ⬜ | Fix in `data/overrides.yaml` (file not created yet) |
| L2 | `TEST_MODE_PIN` | Builder | ❓ | Set it in `.env`; the console's test-mode switch stays locked until then |
| L3 | VM deploy key | Builder | ❓ | Add the VM's read-only key in GitHub (DEPLOYMENT §6) |
| L4 | Hindi and English voices | Builder | ⬜ | Still Kore; optional |
| L5 | Commit `PROGRESS.md`, `CLAUDE.md`, the verifier and noise cancellation | Claude | ✅ | Committed with the Friday-night call fixes |
| L6 | Noise filter: A choppy, B clean (builder) | Builder | ✅ | BVCTelephony stays on |
| L7 | Natural conversation under teasing: one opening, wrong number only when said, closing line then hang-up | Builder + Claude | ✅ | Live call 8a0e: one greeting, one goodbye then hang-up; verifier corrects the live outcome. Gemini Live still re-greets occasionally (known) |
| L8 | Agent's speech cut off by a sound on the line (noted, not fixed) | Claude | ⏸️ | Real call c_1205-192711-6423 (6 Dec, 00:58 IST): as the agent began "ఎన్ని యూనిట్లు ఉన్నాయి?" (0:46.3), Gemini Live took about 11 s of line sound as the builder speaking, stopped its own speech (the builder heard silence), transcribed it as "హలో." (the builder said nothing), then answered after 5.8 s with "సారీ అండి…" and the call went on normally. Cause not proven (line noise, echo from the phone, or a dropout); the call log has no speech-cut or speech-start events. **If it happens again:** (1) log agent/user state changes and cut speeches in the call log; (2) set Gemini Live `realtime_input_config.automatic_activity_detection.start_of_speech_sensitivity = START_SENSITIVITY_LOW` (google-genai has it; LiveKit's RealtimeModel takes `realtime_input_config`), from `config.yaml`; check short answers still get through with the `short_answers` simulated bank and that replies stay ~0.4–0.5 s; (3) ask whether the phone was on speaker. **Update:** both calls were on speakerphone (echo of the agent's voice is the likely cause); logging (1) is now done; test calls are taken at the ear |
| L9 | Conditional hold ("we reserve once the family comes and submits") | Claude | ⬜ | Hold call c_1205-195729-821b: the live agent set hold_confirmed; the verifier proposed hold_confirmed = no, which the no-word check refused, so the outcome became unclear (safe: no SMS, "no clear answer"). Better: a `conditions` fact on the hold call, so the summary says what they will do and the not-held SMS can be sent. Real blood banks often answer this way |

## Cut so far
_None yet. F5.5 (cascade set-up) is kept as an alternative, not cut._
