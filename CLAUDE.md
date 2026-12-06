# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project state

This folder holds **LifeCall**, an entry for the *Build with Google Gemini* hackathon (PS 04, Open Innovation: Real-World Voice AI). **No code exists yet**: only the context pack in `docs/`. There are no build, lint or test commands until the `lifecall` repo is forked from AgentHire (see below). When code lands, replace this section with the real commands.

**Ignore `C:\Users\WTSL_HYD\Downloads\CLAUDE.md`** (an ancestor file that also loads here). It describes SevaMitra, a different Paytm project using Sarvam STT/TTS and mock Paytm APIs. For LifeCall, Gemini is the core model stack and nothing about Paytm, merchants or Soundbox applies.

Build window ends **6 Dec 2026**; prototype evaluation is 7–13 Dec. Demo-first: a working end-to-end flow beats completeness.

## Read these first
- `build/PROGRESS.md`: where the build stands (milestones, blocks, loose ends, next item). Update it at the end of each block, alongside `build/DECISIONS.md`
- `docs/00_README.md`: summary, dates, next actions
- `docs/04_lifecall_solution_design.md`: the engineering spec (flow, data sources, ranking, tools, conversation kinds, data model, guardrails). Items marked *(verify)* must be checked against current docs or real data before you rely on them.
- `docs/05_build_plan.md`: day-by-day plan, AgentHire reuse map, how to test parallel calls, risks, open questions, decisions log
- `docs/06_agenthire_reference.md`: the base engine being reused, with its repo map and run commands
- `docs/03_lifecall_submission.md`: what was promised to the judges (verbatim). Keep the build consistent with it.

## What LifeCall does
A requester states a need by voice ("O-negative, 2 units PRBC, near Gachibowli"). LifeCall finds licensed blood banks or hospitals within 5 km (then 10, then 20 km), **phones 5–10 in parallel** in Telugu, Hindi or English, verifies every answer against the call transcript, ranks the results, calls back to request a hold, and sends the address and a document checklist by SMS/WhatsApp. Two modes: `blood` (group + component + units) and `bed` (ICU / ventilator ICU / NICU / PICU). Prototype scope: Hyderabad, Rangareddy and Medchal-Malkajgiri only.

## Planned architecture (from design §6)
```
React coordinator console ──HTTPS/SSE── FastAPI on Cloud Run ── Firestore
                                             │
                          ADK orchestrator agent (Gemini, Agent Engine)
                          tools: find_facilities, rank_facilities, place_calls_batch,
                                 wait_for_results, request_hold, notify_requester, update_map
                                             │ publish
                                      Pub/Sub "call-jobs"
                                             │
                 LiveKit voice workers ×N ── Gemini Live API (native audio) ── Twilio SIP ── phones
                                             │ transcript
                 Verifier: Gemini structured output + code checks ── Firestore outcome + map ── BigQuery
```
Key pieces that span several files:
- **Conversation engine (from AgentHire `voice/engine/`)**: data-driven. Each call type is an entry in `voice/kinds.yaml` written as **requirements, not scripted lines**; the model writes every sentence in the call's language. New kinds: `blood_bank_availability`, `hospital_icu_availability`, `hold_request`, `requester_brief`. Engine code and kinds must not hard-code scripted Hindi/Telugu (AgentHire had a test enforcing this). Per-language style files set an everyday register.
- **The worker has no model of its own**: every turn goes through the same `TextConversation` the evals use, so text evals exercise exactly what runs on a call. Keep that property when porting the model layer to Gemini.
- **Verifier**: transcript → outcome JSON (schema in design §8.1), then code checks that each fact's `quote` appears in the cited transcript line and each number matches the number spoken, including Hindi/Telugu number words. Failures become `confirmed: false` and show as "not confirmed". No fact appears in the UI without a transcript quote.
- **Data layers for blood**: Govt. Blood Bank Directory (base list and **dial allow-list**) → Google Places (fresh phone numbers; fuzzy-match on name plus ≤300 m) → e-RaktKosh stock (ranking hint only, never shown as an answer) → LifeCall's own call results (the live map, with expiry: blood ~2–3 h, ICU ~30 min).
- **Ranking and widening**: design §5 (score formula, batch size 6, stop at 2 confirmations, retry once on no answer).

## Rules that must hold
- **Test mode is on by default.** Every dial and SMS goes to `DEMO_ROUTE_PHONE`, labelled "answered by builder (test mode)" or "simulated blood bank". The switch is PIN-locked (`TEST_MODE_PIN`). **Never call real blood banks or hospitals during development**, and never present simulated answers as real facilities.
- **Judge modes (builder's decision, 6 Dec; `backend/judge.py`)** are the only exception: from the console's "Who answers" pop-up, with no PIN (only judges get the link), a visitor may have their own mobile ring (`my_phone`), or have up to 3 real blood banks phoned (`real`) with the `blood_bank_test_check` kind: an AI's enquiry that never claims a patient is waiting, never a hold call. Keep the site-wide caps in `config.yaml` (`judge:`) and in `can_dial()`.
- **Only `place_calls_batch` / `request_hold` may dial, and only through `can_dial()`** (allow-list, approval, rate limits, cool-down, do-not-call, max calls per request). Only the messages module sends SMS/WhatsApp, through `can_message()`.
- **The model decides; code guards.** Put in code only what must never go wrong: who may be dialled, that facts quote real transcript lines, and that a call can't end before its outcome is known.
- The agent never claims to be human, never negotiates price (it only records charges if stated), and never gives medical advice or suggests substitute blood groups or components.
- **Google Places terms:** store only `place_id` long-term. Fetch phone numbers and opening hours fresh when building a call batch.
- **Gemini must stay central.** It carries 25% of the score: Live API for calls, structured output for the parser and verifier, ADK on Agent Platform for the orchestrator. Sarvam STT is a fallback only if allowed and needed.
- Minimal patient data (a name only for a hold, with consent); mask phone numbers in the UI.
- Reusing AgentHire code must be credited in the README ("what came from earlier work"). Confirm the hackathon Terms on code reuse before forking.

## Reference: AgentHire commands (the base being forked)
Until LifeCall has its own, these are the commands the fork starts from (Python 3.12 via `uv`, Node for `web/`):
```
uv venv --python 3.12 && uv pip install -r pyproject.toml
npm --prefix web install
python -m uvicorn backend.main:create_app --factory --port 8000
python -m voice.worker dev
npm --prefix web run dev
python -m pytest              # no-network tests
npm --prefix web test
python -m evals.run           # a model plays the other side; results in evals/last_run.md
python -m voice.text_mode --language te --calling "<name>" --work "..." --area "<locality>"
```
LifeCall swaps SQLite for Firestore, OpenAI and Sarvam for Gemini, and AWS for Cloud Run (plus a GCE VM if a long-lived LiveKit worker doesn't fit Cloud Run).
