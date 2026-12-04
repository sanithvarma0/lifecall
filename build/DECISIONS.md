# LifeCall: Decisions

Newest at the bottom. Earlier decisions (idea choice, submission) are in `../docs/05_build_plan.md` §9.

| Date | Area | Decision | Why |
|---|---|---|---|
| 2 Dec 2026 | Scope | Blood mode is core. ICU beds are a stretch goal. | About 4 days solo; one mode working end to end beats two half-built ones |
| 2 Dec 2026 | Scope | Calls in Telugu, Hindi and English. Tamil is roadmap. | Hyderabad demo; AgentHire style files exist for te/hi |
| 2 Dec 2026 | Demo | 1–2 real calls to the builder's phone(s), the rest simulated blood banks (Gemini personas). All labelled. | Shows real telephony and still reaches 6 parallel calls; never calls real facilities |
| 2 Dec 2026 | Infra | Lean: ADK + Gemini Live + structured output + Firestore + Google Cloud hosting (made a Compute Engine VM in the Hosting row below), with in-process fan-out of calls. Pub/Sub, BigQuery and Agent Engine are stretch goals. | Keeps the Gemini usage visible while cutting setup risk |
| 2 Dec 2026 | Voice | Try both Gemini paths on Day 1: cascade (Google STT → Gemini Flash in the AgentHire engine → Chirp 3 HD) and Gemini Live `gemini-3.8-live`. Sarvam is the backup | Speech-to-speech gave bad Telugu transcripts in AgentHire; grounding depends on the transcript, so test before committing |
| 2 Dec 2026 | Speech | Google speech-to-text/text-to-speech first; Sarvam only if Google's Telugu fails | Keeps the stack all-Google for the 25% Gemini score |
| 2 Dec 2026 | Voice | Simulated blood banks are Gemini Live personas | Shows Gemini Live with no grounding risk (LifeCall transcribes them itself) |
| 2 Dec 2026 | Models | Vertex AI / Agent Platform; model IDs in `.env`; no `gemini-2.5-*` (shut down 1 Dec 2026) | Credit billing and the Gemini Enterprise story |
| 2 Dec 2026 | Orchestrator | ADK coordinator agent inside the back end, with code guards in its tools; Agent Engine is a stretch goal | Visible ADK use without deployment risk |
| 2 Dec 2026 | Hosting | One Compute Engine VM in asia-south1 (back end + worker + web), Caddy HTTPS, systemd | Long-lived LiveKit worker and in-process SSE; proven AgentHire pattern |
| 2 Dec 2026 | Data | Firestore for everything | Visible Google stack; one store |
| 2 Dec 2026 | Memory | No Mem0 or Hindsight. The engine state holds in-call memory, ADK session + Firestore hold per-request memory, and code-written facility notes in Firestore are the long-term memory. Memory Bank is a stretch goal | Facts must come from this call's transcript; minimal patient data; no extra latency or setup |
| 2 Dec 2026 | Data | Facility data must come from legitimate live sources, not a static snapshot. e-RaktKosh is the leading candidate (see `DATA_SOURCES.md`) | Builder's requirement; e-RaktKosh showed same-day stock updates for Hyderabad |
| 4 Dec 2026 | Data | e-RaktKosh directory (daily) and stock (at request time, cached 10 min) through its public JSON endpoints; Google Places for `place_id`, lat/lng (re-geocoded every 25 days) and phone at call time; Eka Care API tested on Day 1 as the documented route to the same stock. The 2017 directory CSV is a fallback only | Live, official data, verified working on 2 and 4 Dec; Places stays inside its free caps and its caching terms |
| 4 Dec 2026 | Orchestrator | The ADK agent drives the search flow (find → hints → rank → call batch → wait → summary → hold → notify); code guards sit inside the tools | Strongest Gemini/agent story; guards keep dialling safe |
| 4 Dec 2026 | Calls | Stop rule: after 2 confirmations, start no new calls; running calls finish naturally | Nobody is cut off mid-sentence; extra confirmations give more choice |
| 4 Dec 2026 | Demo | Each batch: 1 real call to the builder's phone, 5 simulated blood banks whose personas are seeded from live e-RaktKosh stock plus a set behaviour, all labelled | One phone can take only one call at a time; simulated answers still follow real data |
| 4 Dec 2026 | Request | Gemini Flash parses the request straight from audio with a response schema | One call instead of speech-to-text plus a parser |
| 4 Dec 2026 | Process | Keep discussing each design doc before coding | Builder's choice |
| 4 Dec 2026 | Repo | New repo (the `Gemini_Hack/` folder). Modules are copied in from AgentHire and SevaMitra, not forked; the README credits both | Builder's choice: clean history; only what LifeCall needs |
| 4 Dec 2026 | Calls | The agent never claims to be human and says it is an AI **when asked** (not in the opening) | Builder's choice: sounds more natural; still honest |
| 4 Dec 2026 | Calls | Each batch starts in the language the coordinator picks with the request (default Telugu) and follows the other side's switches | Clear Telugu demo; speech-to-text is set to that language at call start |
| 4 Dec 2026 | Verifier | A fact counts only if its quote is from the **other side's** line; numbers are checked with a te/hi/en number-words table | Our agent's own words must never prove a fact |
| 4 Dec 2026 | Agent | The map is not an agent tool (pins update from verified outcomes); `request_hold` refuses without the coordinator's approval | Fewer tools for the model; a human approves holds |
| 4 Dec 2026 | Docs | ARCHITECTURE stays separate from the HLD; it covers the runtime, Google Cloud map, audio path, trust boundaries, capacity, observability and cost | Builder's choice |
| 4 Dec 2026 | Security | Secrets in Secret Manager, loaded at service start into tmpfs (`/run/lifecall/env`); the VM's attached service account for Vertex AI and Firestore (no key files) | No secrets on disk; standard Google practice |
| 4 Dec 2026 | Ops | Ops Agent ships logs to Cloud Logging (structured JSON, no phone numbers or transcripts); demo KPIs computed from our own events in the console; no Monitoring dashboards | Remote debugging during the demo at low setup cost |
| 4 Dec 2026 | Data | Firestore TTL: transcripts/calls 7 days, requests/audit 30 days | Minimal data retention (DPDP) |
| 4 Dec 2026 | Deploy | Public URL `https://<vm-ip>.sslip.io` with Caddy's automatic HTTPS, on a static IP | Zero setup; worked for AgentHire |
| 4 Dec 2026 | Deploy | Private GitHub repo; the VM pulls tagged commits with a read-only deploy key; `scripts/deploy.ps1` deploys over IAP, refuses while a call is live, and rolls back on a failed health check | Safe, repeatable deploys and rollback to any tag |
| 4 Dec 2026 | Deploy | New GCP project `lifecall-hack-<suffix>` linked to the billing account with the $100 credit; budget alerts at 50% and 80% | No project exists yet |
| 4 Dec 2026 | Deploy | Ubuntu 24.04 on e2-standard-4; SSH only through IAP; laptop development uses `-dev` agent names | Locked-down VM; laptop runs and the VM never take each other's calls |
| 4 Dec 2026 | Plan | About 16 h a day until Sun 6 Dec; submit by Sunday 20:00. Milestones M1–M7 with go/no-go checks and a cut list (BUILD_PLAN.md) | Shortlisted 2 Dec; credit redeemed |
| 4 Dec 2026 | Voice | Voice test narrowed to Gemini 3.8 Live (B) vs the Gemini-transcription cascade (A1); Sarvam only if both fail; A2 dropped | Time |
| 4 Dec 2026 | Judges | Feedback (2 Dec) answered with: a noisy-line test plus a per-turn latency display, a cost-per-search panel, and a Safeguards screen + README section | Judges asked for latency on noisy lines, unit economics and safeguards |
| 4 Dec 2026 | Calls | AI disclosure stays "only when asked" (never claims to be human), explained in the Safeguards section | Builder's choice, after the judges' feedback |
| 4 Dec 2026 | Scope | Tamil stays roadmap, despite the judges naming it | Time; the engine is language-driven, so it's cheap to add later |
| 4 Dec 2026 | Billing | Checked in the console: hackathon credit ₹9,244.13 (≈ $100, until 1 Jan 2027) and a welcome credit ₹28,569 (≈ $300, until 20 Feb 2027) on "My Billing Account"; no Gemini Enterprise subscription or free trial | Facts for planning |
| 4 Dec 2026 | Orchestrator | Deploy the ADK agent to **Vertex AI Agent Engine** on Sunday (1.5 h, after the smoke tests). Its tools call the back end's token-checked `/agent-api/*`, so the guards stay in the back end; `AGENT_RUNTIME=local` is the fallback | Visible Agent Platform use, paid by the credits, with no demo risk |
| 4 Dec 2026 | Scope | Registering in the **Gemini Enterprise app** is roadmap | Pay-as-you-go needs purchased prepaid credits (≥ $5), most likely not covered by promo credits; unclear whether pay-as-you-go licences allow custom ADK agents |
| 4 Dec 2026 | Setup | Project `lifecall-hack-0412` created and linked to "My Billing Account"; 12 APIs enabled; budget "LifeCall" ₹9,244 measured before credits (so the alerts track how much of the credit is used) | DEPLOYMENT §1 done |
| 4 Dec 2026 | Setup | Service account `lifecall-vm@lifecall-hack-0412.iam.gserviceaccount.com` with 6 roles; Firestore `(default)` Native in asia-south1 (free tier on); TTL on `expire_at` for calls, items, requests, audit_log and stock_snapshots | DEPLOYMENT §2–3 done |
| 4 Dec 2026 | Models | Probed regions: Live in asia-south1; Flash and transcribe-live only on global; Flash-Lite in asia-south1. A location per model in `.env`; the conversation uses `thinkingLevel: LOW`; Flash-Lite joins the Day-1 test as the cascade's conversation model | Measured: Flash 1.5–2.2 s (low thinking) vs Flash-Lite about 0.9 s in Mumbai |
| 4 Dec 2026 | Models | Text-call results through `TextConversation` (2,700-token instructions + 4 tools). **3.8 Flash at LOW:** about 7 s to the first word; correct facts and outcome; about 20 s per turn. **3.5 Flash-Lite at LOW:** 0.6–1.4 s per turn in Telugu, tools called correctly. But its goodbye added made-up, inappropriate sentences, and it skipped two optional facts. So: Flash is too slow for live turns, and Flash-Lite needs a guard on closing lines plus evals. Gemini Live (option B) becomes the first candidate for the call test | Measured on real calls to Vertex |
| 2 Dec 2026 | Safety | Test calls and SMS go to the builder's own mobile, set as `DEMO_ROUTE_PHONE` in `.env` (the number is not written in the docs) | Never call real facilities |
