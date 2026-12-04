# LifeCall: Build with Google Gemini hackathon (context pack)

This folder is the full context for my entry in the **Build with Google Gemini** hackathon (YourStory + Google Cloud + Hack2skill). Load it at the start of a local coding session so the assistant knows the event, the idea, what was submitted and what to build.

- **Team name:** E Nagaraniki Em Aindi
- **Team leader:** Sanith Kumar (solo team; teams of 1–4 allowed)
- **Idea:** **LifeCall**, a voice agent that finds emergency blood and ICU beds by phoning blood banks and hospitals in parallel, in their language, and returns confirmed availability in minutes
- **Problem statement / track:** PS 04, Open Innovation: Real-World Voice AI with Google Gemini
- **Status (as of Tue 1 Dec 2026, 14:49 IST):** idea submission **done and updated**; "taken forward for evaluation" = **Yes**. Waiting for shortlisting (closes 4 Dec). The build should start now.

## Files in this pack

| File | What it contains |
|---|---|
| `00_README.md` | This index, a one-page summary, key dates and the next actions |
| `01_hackathon_overview.md` | Everything about the event: organisers, eligibility, dates, prizes, judging weights, deliverables, FAQ, links, support contacts |
| `02_idea_journey.md` | Every idea considered, in order, with why each was dropped or kept (includes the earlier Nirikshak submission text) |
| `03_lifecall_submission.md` | **The final submission, word for word**: four form fields, track, deck slide by slide, confirmation email details, facts and sources |
| `04_lifecall_solution_design.md` | Product and technical design: flows, data sources, search logic, agent and tools, conversation kinds, data model, guardrails, architecture, cost |
| `05_build_plan.md` | What to build, day by day; AgentHire reuse map; demo plan; testing parallel calls; prototype submission checklist; risks; open questions |
| `06_agenthire_reference.md` | Summary of my earlier project AgentHire, which is the base engine for LifeCall |

## One-page summary

**Problem.** In an emergency in India, finding blood or an ICU bed still means phoning one hospital or blood bank after another. Portals exist (e-RaktKosh), but stock is not updated reliably: around 22% of blood banks update rarely or never, and in Maharashtra 93 government blood banks were fined for missing daily updates. National supply roughly matches demand but is unevenly spread, so the needed unit often sits in a blood bank nobody thought to call.

**Solution.** A coordinator or family member states the need by voice ("O-negative, 2 units packed red cells, near Gachibowli, urgent"). LifeCall picks licensed facilities within 5 km (then 10, then 20 km), **calls 5–10 at once** in Hindi, Telugu, Tamil or English, asks each the same questions (in stock now? units? documents? hold time?), **verifies every answer against the call transcript**, ranks the results, calls back to **request a hold**, and sends address + checklist by SMS/WhatsApp. Every call refreshes a **live availability map**.

**Why it can win.**
- Strong, emotional, India-specific story (everyone remembers the COVID hunt for beds and oxygen).
- A memorable demo: parallel live calls, confirmed blood in about 90 seconds.
- Heavy Gemini use: Live API (voice), structured output (verifier), ADK on Gemini Enterprise Agent Platform (orchestrator), grounding.
- **Build risk is low** because the hard parts (real phone calls, turn-taking, grounding checks) already work in AgentHire.

**Stack (planned).** Gemini Live API · Gemini structured output · Gemini Enterprise Agent Platform + ADK · Gemini Enterprise grounding · LiveKit Agents + Twilio SIP · Cloud Run · Firestore (geohash) · Pub/Sub · BigQuery · Google Maps Places API · Govt. Blood Bank Directory + National Hospital Directory · React console · SMS/WhatsApp.

## Key dates (IST)

| Date | Milestone |
|---|---|
| 3 Dec 2026, 11:59 PM | Registration, team formation and idea submission close (**done**) |
| 4 Dec 2026, 11:59 PM | Idea evaluations end; shortlist announced on a rolling basis (top-team module ends 4 Dec, 2:44 PM) |
| **6 Dec 2026** | **Prototype development phase ends** (per the event page; confirm on the dashboard once shortlisted) |
| 7–13 Dec 2026 | Prototype submission evaluations |
| 15 Dec 2026 | Announcement of top teams |
| 18–19 Dec 2026 | Virtual Demo Day / finale |

## Next actions (in order)

1. Check the hackathon **Terms & Participation Guidelines** on reusing my own earlier code (AgentHire).
2. Create the GCP project; enable Vertex AI / Gemini, Cloud Run, Firestore, Pub/Sub, BigQuery, Places API, Secret Manager.
3. Fork AgentHire into a new `lifecall` repo.
4. Download the **Blood Bank Directory** CSV (data.gov.in / AIKosh) and the **National Hospital Directory**; filter to Hyderabad, Rangareddy, Medchal.
5. Port the model layer to **Gemini Live API**; write the new conversation kinds (blood bank call, hospital ICU call, hold call-back).
6. Build the orchestrator (parallel calls via Pub/Sub), verifier, hold + SMS, coordinator console + map.
7. Deploy on Cloud Run, record the 1–2 minute demo video, post on LinkedIn (#BuildwithGemini; tag Google Cloud, YourStory, Hack2skill).
8. When shortlisted: redeem the **$100 Google Cloud credits** and submit the prototype in the dashboard module.
