# LifeCall

**Build with Google Gemini** hackathon, PS 04 (Open Innovation: Real-World Voice AI). Team *E Nagaraniki Em Aindi*.

In an emergency, finding blood in India still means phoning one blood bank after another, because portal stock is often out of date. Tell LifeCall what you need ("O-negative, 2 units packed red cells, near Gachibowli"), in Telugu, Hindi or English. It finds licensed blood centres nearby from live government data and **phones 6 of them at the same time** in their language. It keeps only the answers it can **prove from the words said on the call**, requests a hold, and texts you the address and the documents to bring.

> **Status (4 Dec 2026):** being built. This README fills in as each part lands. Design docs are in [`build/`](build/); the original idea and submission are in [`docs/`](docs/).

## Safety first: test mode
- **LifeCall never calls real blood banks or hospitals in this prototype.**
- Every real call goes only to the builder's own phone. Every other call is answered by a **simulated blood bank** (a Gemini Live persona). Each answer is labelled as one or the other.
- The test-mode switch is PIN-locked.

## Built on Google
- **Gemini on Vertex AI** (Gemini Enterprise Agent Platform):
  - Gemini 3.8 Live for phone conversations and simulated blood banks
  - Gemini 3.8 Flash and Flash-Lite for the conversation engine
  - structured output for parsing requests and verifying calls
- **ADK** coordinator agent, deployed to **Vertex AI Agent Engine**
- **Firestore**, **Compute Engine**, **Secret Manager**, **Cloud Logging**
- **Google Maps Places API**

## Where the data comes from
- **e-RaktKosh** (Ministry of Health and Family Welfare, built by C-DAC): live blood-centre directory and stock, used only as a ranking hint, never shown as an answer.
- **Google Places:** location and current phone numbers.
- **LifeCall's own verified calls:** the answers.

Details are in [`build/DATA_SOURCES.md`](build/DATA_SOURCES.md).

## What came from earlier work
LifeCall reuses parts of two earlier projects by the same builder. The problem, call types, data pipeline, parallel calling, simulated blood banks and verifier are new for LifeCall.

| From | What | Where in LifeCall |
|---|---|---|
| **AgentHire** (Builders 2026, 21–22 Nov 2026) | The data-driven conversation engine: call-type loader, call state, the four live tools, prompt builder, speech-text helpers, opening check | `voice/engine/` (copied, unchanged except comments) |
| AgentHire | Telugu and Hindi style guides | `voice/style/` |
| AgentHire | Quote matching used for grounding | `backend/text_match.py` |
| AgentHire | Typed models the engine depends on | `backend/models.py` (rewritten for blood-bank calls) |
| **SevaMitra** (Paytm merchant voice agent) | Twilio + LiveKit SIP set-up script | `scripts/setup_phone.py` |

More modules (worker, dialler, guardrails, event stream, test-mode switch) are copied in as each is adapted. Each one is added to this table when it lands.

## Running it (so far)
Python 3.12 with [uv](https://docs.astral.sh/uv/):
```powershell
uv sync
```
```powershell
uv run pytest
```
Copy `.env.example` to `.env` and fill in values. **Never commit `.env`.**

## Roadmap
- Tamil and more languages (the engine is language-driven: a style file, number words and evals per language)
- ICU bed search
- Calling real facilities, with their consent
- Registering the agent in the Gemini Enterprise app
