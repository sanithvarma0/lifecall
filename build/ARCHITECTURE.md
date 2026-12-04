# LifeCall: Architecture (how it runs)

_Status: v1, agreed 4 Dec 2026. `HLD.md` says what each part does; this doc says how the system runs on Google Cloud: services, runtime, audio path, trust boundaries, capacity, observability and cost. Items marked *(verify)* are Day-1 checks._

## 1. Google Cloud map (the judge-facing diagram)
```mermaid
flowchart LR
  subgraph Browser
    C[Coordinator console<br/>React]
  end
  subgraph GCP["Google Cloud project (asia-south1)"]
    subgraph VM["Compute Engine VM · e2-standard-4"]
      CAD[Caddy HTTPS]
      API[FastAPI back end<br/>ADK coordinator agent<br/>verifier · guards · adapters]
      CW[Caller worker<br/>lifecall-caller]
      FW[Facility worker<br/>lifecall-facility]
    end
    AE[Vertex AI Agent Engine<br/>ADK coordinator agent<br/>fallback: in the back end]
    SM[(Secret Manager)]
    FS[(Firestore<br/>Native, TTL)]
    LOG[Cloud Logging<br/>Ops Agent]
    subgraph Vertex["Vertex AI · Gemini"]
      G1[Gemini 3.8 Flash<br/>ADK agent · conversation · audio parsing]
      G2[Gemini 3.8 Live<br/>simulated blood banks · Day-1 candidate for calls]
      G3[Gemini writer model<br/>verifier, structured output]
      G4[Google speech-to-text / Chirp 3 HD TTS<br/>Day-1 candidates]
    end
    PL[Maps Places API New]
  end
  LK[LiveKit Cloud<br/>rooms · agent dispatch · SIP]
  TW[Twilio<br/>SIP trunk · SMS]
  PH[(Builder's phone<br/>test mode)]
  ERK[e-RaktKosh<br/>MoHFW / C-DAC]
  EKA[Eka Care ABDM API]

  C -- HTTPS / SSE --> CAD --> API
  C -. listen-only WebRTC .-> LK
  API --> FS
  API -- run request --> AE
  AE -- tool calls over HTTPS /agent-api --> CAD
  AE --> G1
  API --> G1 & G3
  API --> PL
  API --> ERK & EKA
  API -- rooms, dispatch, SIP dial --> LK
  API -- SMS --> TW
  CW & FW <-- jobs, audio --> LK
  CW --> G1 & G4
  FW --> G2
  CW & FW -- events --> API
  LK <-- SIP --> TW <--> PH
  SM -. secrets at start-up .-> VM
  VM -. logs .-> LOG
```
**Where each Gemini capability shows (25% of the score):**

| Capability | Where | Visible in the demo as |
|---|---|---|
| **Agent (ADK) with tools, on Agent Platform** | The coordinator agent deployed on Vertex AI Agent Engine (in-process fallback) | The `agent.step` timeline: find → hints → rank → call 6 → wait → summary → hold → notify |
| **Gemini Live (native audio)** | Every simulated blood bank; possibly every caller (Day-1 test) | Natural voices answering in Telugu and Hindi, with interruptions |
| **Multimodal understanding** | Request parsing: audio in, schema out | Speak the need, and chips appear |
| **Structured output** | Verifier (transcript → `CallOutcome`); request parser | Each fact shown with its quote; "not confirmed" badges |
| **Multilingual conversation** | Caller conversation engine (te/hi/en, code-mixed, follows switches) | Mid-call switch from Telugu to Hindi |

## 2. Runtime view (one VM)
| Process | Listens on | Talks to | Restart policy |
|---|---|---|---|
| `caddy` | :80, :443 (public) | API on 127.0.0.1:8000; serves `web/dist` | always |
| `lifecall-api` (uvicorn) | 127.0.0.1:8000 | Firestore, Vertex AI, Places, e-RaktKosh/Eka, LiveKit server API, Twilio | always |
| `lifecall-caller` | none (outbound wss) | LiveKit Cloud; Vertex AI (Gemini, speech); API `/internal/events` | always; **never restart during a demo** |
| `lifecall-facility` | none (outbound wss) | LiveKit Cloud; Vertex AI (Gemini Live); API `/internal/events` | always |
| `google-cloud-ops-agent` | none | Cloud Logging | always |

- **Firewall:** only 80 and 443 are open inbound, plus SSH through IAP. The workers make outbound connections only.
- **Media never touches the VM's public ports.** Audio travels phone ↔ Twilio ↔ LiveKit Cloud ↔ worker, over the worker's outbound WebSocket and WebRTC.
- **HTTPS:** Caddy with automatic TLS on `<vm-ip>.sslip.io` (the AgentHire pattern), or a real domain if one is ready.
- **Job processes:** LiveKit Agents runs each job (each call) in its own child process. Up to 6 caller jobs and 5 facility jobs run at once.
  - Keep 2 idle processes warm per worker, so TLS setup and imports are done before the phone rings (SevaMitra lesson).

## 3. Audio path of one call
```mermaid
sequenceDiagram
  participant P as Phone (builder)
  participant T as Twilio (Singapore edge)
  participant L as LiveKit Cloud room
  participant W as Caller worker job
  participant G as Gemini (Vertex)
  participant A as API
  A->>L: create room, dispatch lifecall-caller
  L->>W: job (metadata: need, facility, language)
  W-->>A: agent joined
  A->>L: create_sip_participant(to=DEMO_ROUTE_PHONE)
  L->>T: SIP INVITE
  T->>P: ring
  Note over W: prepares the opening while it rings
  P-->>W: answers (sip.callStatus=active), wait 1 s
  loop each turn
    P->>W: speech (via T, L)
    W->>G: STT / turn to Gemini (cascade) or audio stream (Live)
    G-->>W: reply text/audio (streamed)
    W->>P: TTS audio (via L, T)
    W-->>A: call.line, call.fact events
  end
  W-->>A: call.ended (full transcript)
  A->>G: verifier (structured output)
  A-->>A: grounding checks → outcome → availability → SSE
```
- **A simulated call** is the same, except no SIP leg: the API dispatches `lifecall-facility` into the room, and both agents exchange audio inside LiveKit.

**Latency budget per turn (cascade, target ≤ 2.0 s from the end of their speech to the start of our audio):**

| Hop | Budget |
|---|---|
| End-of-turn detection (local VAD; max delay 1.5 s, usually less) | 0.4–0.8 s |
| STT final result | 0.2–0.3 s |
| Gemini Flash first sentence (streamed) | 0.5–0.8 s |
| TTS first audio | 0.2–0.3 s |
| Network: Twilio ↔ LiveKit ↔ VM ↔ Vertex | 0.1–0.2 s |

- Gemini Live (option B) should come in under 1 s. It's measured in the Day-1 test.
- **Region** *(verify)*: is each model served from an Indian region, or only `global` / `us-central1`? A US hop adds about 0.25 s per round trip. Pick the nearest region that serves each model, and set it per model in `.env`.

## 4. Trust boundaries and secrets
| Boundary | Rule |
|---|---|
| **Browser → back end** | HTTPS only. The browser never gets a Google credential or a LiveKit token that can publish audio (only listen-only tokens for one room). It never sees a full phone number (masked in the API) |
| **Agent Engine → back end** | The deployed agent's tools call `https://<host>/agent-api/*` with `AGENT_API_TOKEN` (from Secret Manager, given to Agent Engine as an env var). Each call is checked against the request ID and logged. The endpoints only wrap the same guarded tool functions, so `can_dial`, `can_message` and the hold approval still decide. Caddy allows `/agent-api/*` but still blocks `/internal/*` |
| **Workers → back end** | `POST /internal/events` with `INTERNAL_API_TOKEN`. Caddy refuses `/internal/*` from outside the VM |
| **Back end → Google** | The VM's **attached service account**, through Application Default Credentials. No key files. Roles: `aiplatform.user`, `datastore.user`, `secretmanager.secretAccessor`, `logging.logWriter`, `monitoring.metricWriter` |
| **Secrets** | Kept in **Secret Manager**: `twilio-*`, `livekit-*`, `maps-api-key`, `eka-*`, `sarvam-api-key`, `test-mode-pin`, `internal-api-token`, `demo-route-phone`, `allowed-numbers`. A systemd `ExecStartPre` script (`scripts/load_secrets.py`) writes them to `/run/lifecall/env` (tmpfs, mode 0600), which the services read as an `EnvironmentFile`. Nothing is written to the persistent disk or the repo. Local dev uses `.env` (git-ignored) |
| **Places API key** | Restricted to Places API (New), and to the VM's external IP |
| **Dialling and texting** | Only `can_dial()` / `can_message()`. In test mode only `DEMO_ROUTE_PHONE` / `ALLOWED_NUMBERS` can be reached. Every decision goes to `audit_log` |
| **Test-mode switch** | PIN from Secret Manager. Each switch is audited, and the mode shows on every screen |
| **Personal data** | A requester's name and phone only for a hold, with consent. Masked in the UI. Transcripts and calls get a Firestore **TTL** of 7 days (`expire_at`); requests and audit records 30 days |
| **Simulated blood banks** | The facility worker receives only its persona. It cannot read Firestore and cannot dial |

## 5. Capacity (one batch of 6)
| Resource | Needed at once | Limit to check *(verify)* |
|---|---|---|
| LiveKit agent sessions | 6 callers + 5 facility personas = **11** | LiveKit Cloud plan concurrency |
| LiveKit SIP participants | 1 (the builder's phone) | Plan SIP limits |
| Twilio | 1 outbound call; SIP trunk dial rate (default about 1 call per second) | Trunk CPS. Only 1 real call per batch, so this is fine |
| Gemini Live sessions | 5 (personas), or 11 if the callers also use Live | Vertex concurrent Live sessions per project/region |
| Gemini Flash requests | About 6 streams × 1 turn every 3–5 s ≈ 1.5–2 requests/s, plus the agent and verifier | Vertex requests per minute for the model |
| Google STT / TTS streams | 6 + 6 (cascade only) | Speech quotas |
| VM | 11 job processes at about 250–350 MB each ≈ 3–4 GB RAM; CPU for local VAD | e2-standard-4 (4 vCPU, 16 GB) has headroom |
| e-RaktKosh | 3–6 requests per search, at most 1 per second | Polite-use rules (DATA_SOURCES §2.2) |

**If a limit is too low:**
- First, drop to batch size 4 (1 real + 3 simulated). It's set in `config.yaml`.
- Then, run personas in text mode behind TTS. That's a last resort, because the demo loses Gemini Live.

## 6. Observability
- **Logs:**
  - All three services log **structured JSON** to stdout, with `request_id`, `call_id`, `component` and `event`.
  - The **Ops Agent** ships journald to **Cloud Logging**, where logs can be searched by request or call during the demo.
  - Logs never include full phone numbers, secrets or full transcripts (only line counts).
- **Audit:** `audit_log` in Firestore records every dial, SMS, guard refusal and mode switch.
- **Demo KPIs, shown in the console and computed from our own events:**
  - calls live
  - confirmed count
  - **time to first confirmation**
  - time from confirm to first dial (target ≤ 30 s)
  - per-turn latency (worker timing events)
- **After a run:** `scripts/run_report.py` prints each request's timeline (tool steps, call states, outcomes, latencies) from Firestore, for debugging and for the README.

## 7. Cost
**Per request:**
- 6 calls, each ≤ 3 min
- 1 hold call
- 1 SMS
- about 25 agent, verifier and parser calls

**Prices to look up on Day 1** *(verify)*:
- Gemini Live audio per minute (in and out)
- Gemini Flash per million tokens
- Google STT/TTS per minute or character
- Twilio voice per minute to India and SMS to India
- LiveKit Cloud agent minutes and SIP minutes

**Formula:**
```
cost_per_request ≈ 5 sims × 3 min × Live_rate×2 (two sides inside one room, the caller's side counted only if it uses Live)
                 + 6 callers × 3 min × (STT + TTS rate)          # cascade
                 + ~60k Flash tokens × Flash_rate
                 + 1 real call × 3 min × Twilio_India_rate + 1 SMS
                 + Places (inside the free caps)
```
**Budget (from the design's $100 credit):**

| Item | Amount |
|---|---|
| Gemini Live | $45 |
| Flash, structured output and speech | $20 |
| VM, Firestore, Secret Manager and Logging | $15 (e2-standard-4 for about a week) |
| Buffer | $20 |

Twilio and LiveKit are billed outside the Google credit.

**Guard:** `batch.size` and `calls.time_cap_s` cap the spend per request. A budget alert at $50 and $80 is set in Cloud Billing.

## 8. Main architectural trade-offs
| Choice | Instead of | Because |
|---|---|---|
| One VM, three services | Cloud Run + Pub/Sub | Long-lived LiveKit workers and in-process SSE; proven in AgentHire. Cloud Run is roadmap |
| One room per call, agent dispatch | One worker per phone line | Calls are isolated, parallel and listenable; same code for real and simulated calls |
| Back end decides, workers only converse | An agent in the worker deciding whom to call | Dialling stays behind code guards; workers can't be talked into dialling |
| Cascade or Live, chosen by test | Committing to Live up front | Grounding depends on transcript quality in Telugu/Hindi (AgentHire lesson) |
| Firestore with TTL | SQLite / Postgres | Managed, visible Google service; TTL handles data retention |
| Secret Manager + attached service account | `.env` / key files on the VM | No secrets on disk; standard Google practice |
