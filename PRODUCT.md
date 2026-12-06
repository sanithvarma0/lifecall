# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
- **Primary: a family member of a patient who needs blood** (confirmed 6 Dec). They are stressed, often in a hospital corridor or at a bedside, and use LifeCall once, for one emergency, not as a daily tool. They have just been told by a doctor what to find (blood group, component, units) and need to know, fast, where the blood is and what to bring.
- **Also, today: hackathon judges** (Build with Google Gemini, PS 04), who open the public site on a laptop and watch the demo video. They must understand within seconds what is happening, what is real and what is simulated, and why the answers can be trusted.
- The code calls the screen a "coordinator console" (a hospital or NGO coordinator was an earlier idea); the family member is the user to design for. *(Inferred from the answer: whether the name "coordinator console" stays is open.)*

## Product Purpose
In an emergency in India, finding blood still means phoning one blood bank after another, because portal stock is often hours out of date. LifeCall takes the need in one sentence (typed or spoken, in Telugu, Hindi or English), finds licensed blood centres nearby, phones several at the same time in the language they speak, and shows only the answers it can prove from the blood bank's own words. It then asks the best centre to keep the units aside, once the family approves, and sends the address, a map link and the documents to bring.

Success for the family: a verified "yes, N units, bring these documents" from a named centre within about two minutes, and knowing exactly where to go.

## Positioning
- **Proof, not claims.** Every fact shown carries the blood bank's own words from the call, and code checks the words and the numbers before anything is shown as confirmed. Anything else is labelled "not confirmed". A portal or a call centre can say "available"; LifeCall shows what the blood bank actually said.
- **Many calls at once, in the caller's language.** Gemini Live phones several centres in parallel in Telugu, Hindi or English, following the language the blood bank speaks.
- **Live government data decides who may be called** (the e-RaktKosh directory of licensed centres); portal stock is only a hint, never shown as an answer.

## Operating Context
- One request, start to finish in roughly two to four minutes: state the need → confirm what was understood → watch the calls happen → read the verified answers → approve a hold at one centre → receive the SMS.
- Used on a phone or a laptop equally (confirmed 6 Dec). Judges mostly use a laptop; the demo video is recorded on a laptop screen.
- The family watches while calls are live: progress, each call's transcript as it happens, and answers arriving one by one. Waiting is part of the experience.
- **Test mode is always on in this prototype.** On the public site every call is answered by a simulated blood bank (a Gemini Live persona); in the builder's own tests a real call rings only the builder's phone. No real blood bank or hospital is ever called.

## Capabilities and Constraints
- **Request intake:** typed or spoken; Gemini reads it into group, component, units and place; the person confirms before anything is called ("Nothing is called until you confirm").
- **Search and ranking:** licensed centres from e-RaktKosh in Hyderabad, Rangareddy and Medchal-Malkajgiri (157 today), shown on a map; ranked using portal stock as a hint (shown with its age, labelled "not an answer").
- **Parallel calls:** 3 simulated calls per request on the public site (up to 6 in the design); each call shows its status and live transcript.
- **Verified results:** each centre's outcome (available / not available / unclear…) with each fact's value and the quote it came from; a ranked summary written by the agent and checked in code.
- **Hold and SMS:** the family approves a hold at one centre; the patient's name is shared only with consent; the family's number only if they choose. The SMS is a preview on the public site.
- **Safeguards screen:** the live rules (test mode, who may be called, AI disclosure, consent, retention) and the latest audit-log decisions.
- **Must always hold in the UI:** test mode visibly on; every simulated answer labelled "simulated" and every builder test call labelled as such; no fact shown without its quote; "not confirmed" shown plainly; phone numbers masked; portal stock never presented as an answer.
- **Language:** all UI labels and buttons in English (confirmed 6 Dec). Telugu and Hindi appear in quotes and transcripts and must render well in their own scripts.
- **No sign-in** on the public site (builder's decision, 6 Dec).
- Stack (existing): React + TypeScript + Vite, Leaflet map, lucide icons; served by Caddy from a Compute Engine VM.
- *Open:* whether the screen keeps the name "coordinator console".

## Brand Commitments
- Name: **LifeCall**. Hackathon team: *E Nagaraniki Em Aindi*.
- Built on Google Gemini (Gemini Live, Gemini 3.8 Flash, ADK on Vertex AI); the hackathon scores Gemini's central role.
- Honesty about what is simulated is part of the identity, not a disclaimer to hide.

## Evidence on Hand
- Live e-RaktKosh directory and stock data (real centres, real addresses).
- Real call transcripts and verified outcomes from the builder's test calls (5–6 Dec) and many simulated runs; the regression evals (14 scenarios, 13/14 on the last full run).
- Measured latency: replies 0.3–0.5 s; first verified answer 1:40–1:56 on the public site.
- **Absent, must not be invented:** no real family or hospital has used LifeCall; no real blood bank has been called; no testimonials, partners, endorsements or usage numbers.

## Product Principles
1. **Proof before reassurance.** Show what the blood bank said, in their words, before any summary; never let a summary claim more than the quotes support.
2. **Calm under stress.** The person is frightened and in a hurry: one clear next step at a time, plain words, no jargon (PRBC is explained as "packed red cells").
3. **Honest about what is real.** Simulated, test-mode and "not confirmed" are always visible and never softened.
4. **The answer the family needs is where to go and what to bring.** Everything on screen serves that, from the first confirmed centre to the SMS.
5. **Ask before acting for the family.** Nothing is called until they confirm; no hold is asked and no name is shared without their approval.

## Accessibility & Inclusion
- Stressed, one-time users on phones, often in bright or harsh hospital lighting: readable contrast, large tap targets, plain language. *(Inferred from the confirmed user and devices.)*
- Telugu and Hindi script in quotes and transcripts must be legible at the sizes used.
