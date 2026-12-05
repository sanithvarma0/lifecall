# LifeCall: Deployment runbook

_Status: v1, agreed 4 Dec 2026. Follow it top to bottom. Laptop commands are PowerShell; VM commands are bash. Items marked *(verify)* are checked the first time through. Secrets never appear in this file._

## 0. Facts
| Item | Value |
|---|---|
| Project | **`lifecall-hack-0412`** (created 4 Dec 2026), linked to "My Billing Account" `01A6A3-DCC32E-871E74`; budget "LifeCall" ₹9,244, alerts at 50% and 80%, measured before credits are applied |
| CLI on this laptop | Use **`gcloud.cmd`** in PowerShell. The machine policy (`AllSigned`) blocks the unsigned `gcloud.ps1` |
| Region / zone | `asia-south1` / `asia-south1-a` |
| VM | `lifecall-vm`, e2-standard-4, Ubuntu 24.04 LTS, 30 GB disk, static IP `lifecall-ip` |
| Service account | `lifecall-vm@<project>.iam.gserviceaccount.com` |
| URL | `https://<static-ip-with-dashes>.sslip.io` (Caddy gets the certificate automatically) |
| Code | A private GitHub repo. The VM pulls tagged commits with a read-only deploy key |
| Install path | `/opt/lifecall`, owned by the system user `lifecall` |
| Services | `lifecall-secrets` (oneshot), `lifecall-api`, `lifecall-caller`, `lifecall-facility`, `caddy`, `google-cloud-ops-agent` |
| Agent names | VM: `lifecall-caller`, `lifecall-facility`. Laptop: `lifecall-caller-dev`, `lifecall-facility-dev` |

## 1. Google Cloud project (laptop, once)
```powershell
$P = "lifecall-hack-<suffix>"
gcloud projects create $P --name="LifeCall"
gcloud billing accounts list
gcloud billing projects link $P --billing-account=<BILLING_ACCOUNT_ID>
gcloud config set project $P
gcloud services enable compute.googleapis.com aiplatform.googleapis.com firestore.googleapis.com secretmanager.googleapis.com places.googleapis.com logging.googleapis.com monitoring.googleapis.com iap.googleapis.com speech.googleapis.com texttospeech.googleapis.com cloudbilling.googleapis.com billingbudgets.googleapis.com
```
- **Check first:** the billing account you link must be the one the hackathon's $100 credit was applied to. Look in Billing → Credits *(verify)*.
- **Budget alerts at 50% and 80%:**
```powershell
gcloud billing budgets create --billing-account=<BILLING_ACCOUNT_ID> --display-name="LifeCall" --budget-amount=100USD --threshold-rule=percent=0.5 --threshold-rule=percent=0.8
```

## 2. Service account and roles
```powershell
gcloud iam service-accounts create lifecall-vm --display-name="LifeCall VM"
$SA = "lifecall-vm@$P.iam.gserviceaccount.com"
foreach ($r in "roles/aiplatform.user","roles/datastore.user","roles/secretmanager.secretAccessor","roles/logging.logWriter","roles/monitoring.metricWriter","roles/speech.client") { gcloud projects add-iam-policy-binding $P --member="serviceAccount:$SA" --role=$r --condition=None }
```
- *(verify)*: whether Chirp 3 HD TTS needs a role beyond the API being enabled.
- **Laptop development** uses your own login: `gcloud auth application-default login`.

## 3. Firestore
```powershell
gcloud firestore databases create --location=asia-south1 --type=firestore-native
gcloud firestore fields ttls update expire_at --collection-group=calls --enable-ttl
gcloud firestore fields ttls update expire_at --collection-group=items --enable-ttl
gcloud firestore fields ttls update expire_at --collection-group=requests --enable-ttl
gcloud firestore fields ttls update expire_at --collection-group=audit_log --enable-ttl
gcloud firestore fields ttls update expire_at --collection-group=stock_snapshots --enable-ttl
```
- The code sets `expire_at` on each document:
  - calls and events: +7 days
  - requests and audit: +30 days
  - stock snapshots: +7 days
- The worker's call-log files on the VM (`data/calls/*.json`, transcripts) are deleted after 7 days by
  systemd-tmpfiles: `sudo cp deploy/lifecall-tmpfiles.conf /etc/tmpfiles.d/lifecall.conf` (installed 6 Dec).
  Keep it the same as `config.yaml` `retention.call_log_files_days` (a test checks this).

## 4. Secrets
- Real values live only in the laptop's git-ignored `.env`.
- `scripts/push_secrets.py` reads the names in §4.1 from `.env` and creates or updates each one in Secret Manager. It never prints a value.
- **Never paste secrets into commands or this file.**
```powershell
uv run python scripts/push_secrets.py --project $P
```

### 4.1 Secret names
| Group | Names |
|---|---|
| LiveKit | `livekit-url`, `livekit-api-key`, `livekit-api-secret`, `livekit-sip-outbound-trunk-id` |
| Twilio | `twilio-account-sid`, `twilio-auth-token`, `twilio-from-number` |
| Maps / data | `maps-api-key`, `eka-client-id`, `eka-client-secret` |
| Fallback speech | `sarvam-api-key` |
| Safety | `test-mode-pin`, `internal-api-token`, `agent-api-token`, `demo-route-phone`, `allowed-numbers` |

- **Non-secret settings** go in `config.yaml` or the unit files, not Secret Manager: project, region, model IDs, `VOICE_MODE`, `TEST_MODE=true`.
- **Places API key:** restrict it to *Places API (New)* only, and to the VM's static IP. Add a second key for the laptop's IP while developing.

## 5. Network and VM
```powershell
gcloud compute addresses create lifecall-ip --region=asia-south1
gcloud compute firewall-rules create lifecall-web --network=default --allow=tcp:80,tcp:443 --target-tags=lifecall-web
gcloud compute firewall-rules create lifecall-iap-ssh --network=default --allow=tcp:22 --source-ranges=35.235.240.0/20
gcloud compute firewall-rules delete default-allow-ssh default-allow-rdp --quiet
gcloud compute instances create lifecall-vm --zone=asia-south1-a --machine-type=e2-standard-4 --image-family=ubuntu-2404-lts-amd64 --image-project=ubuntu-os-cloud --boot-disk-size=30GB --service-account=$SA --scopes=cloud-platform --address=lifecall-ip --tags=lifecall-web --shielded-secure-boot
gcloud compute ssh lifecall-vm --zone=asia-south1-a --tunnel-through-iap
```
- SSH works only through the IAP tunnel. Port 22 is not open to the internet.

## 6. VM set-up (bash on the VM, once)
```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install git curl build-essential debian-keyring debian-archive-keyring apt-transport-https gpg
# Ops Agent → Cloud Logging
curl -sSO https://dl.google.com/cloudagents/add-google-cloud-ops-agent-repo.sh && sudo bash add-google-cloud-ops-agent-repo.sh --also-install
# Caddy (official apt repo)
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt -y install caddy
# Node 20
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt -y install nodejs
# App user, uv, code
sudo useradd --system --create-home --home-dir /opt/lifecall --shell /bin/bash lifecall
sudo -iu lifecall bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
sudo -iu lifecall ssh-keygen -t ed25519 -f /opt/lifecall/.ssh/deploy_key -N "" -C "lifecall-vm"
sudo cat /opt/lifecall/.ssh/deploy_key.pub     # add in GitHub → repo → Settings → Deploy keys (read-only)
```
Then, as `lifecall`:
```bash
git clone git@github.com:<you>/lifecall.git /opt/lifecall/app   # with GIT_SSH_COMMAND="ssh -i ~/.ssh/deploy_key"
cd /opt/lifecall/app && ~/.local/bin/uv venv --python 3.12 && ~/.local/bin/uv pip install -r pyproject.toml
npm --prefix web ci && npm --prefix web run build
```
Finally, install the unit files and Caddyfile from `deploy/` (§7), and enable them:
```bash
sudo cp deploy/*.service /etc/systemd/system/ && sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo systemctl daemon-reload && sudo systemctl enable --now lifecall-secrets lifecall-api lifecall-caller lifecall-facility && sudo systemctl reload caddy
```

## 7. Files in `deploy/`

### 7.1 `Caddyfile`
```
{$SITE_HOST} {
    encode gzip
    @internal path /internal/*
    respond @internal 403
    handle /api/* {
        reverse_proxy 127.0.0.1:8000 {
            flush_interval -1          # SSE
        }
    }
    handle /health {
        reverse_proxy 127.0.0.1:8000
    }
    handle /agent-api/* {
        reverse_proxy 127.0.0.1:8000   # token-checked by the API; used by the Agent Engine deployment
    }
    handle {
        root * /opt/lifecall/app/web/dist
        try_files {path} /index.html
        file_server
    }
}
```
- `SITE_HOST` (for example `34-100-1-2.sslip.io`) is set in `/etc/default/caddy`.
- The workers reach the API at `http://127.0.0.1:8000/internal/events` directly, never through Caddy.

### 7.2 `lifecall-secrets.service`
```ini
[Unit]
Description=LifeCall: load secrets from Secret Manager into tmpfs
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
RemainAfterExit=yes
User=lifecall
RuntimeDirectory=lifecall
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
WorkingDirectory=/opt/lifecall/app
ExecStart=/opt/lifecall/app/.venv/bin/python scripts/load_secrets.py --out /run/lifecall/env
[Install]
WantedBy=multi-user.target
```

### 7.3 `lifecall-api.service`
The two worker units are the same apart from the lines noted below.
```ini
[Unit]
Description=LifeCall API
Requires=lifecall-secrets.service
After=lifecall-secrets.service
[Service]
User=lifecall
WorkingDirectory=/opt/lifecall/app
EnvironmentFile=/run/lifecall/env
Environment=PYTHONUNBUFFERED=1 TEST_MODE=true
ExecStart=/opt/lifecall/app/.venv/bin/uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
```
**Worker differences:**
- `lifecall-caller.service`:
  - `Environment=AGENT_NAME=lifecall-caller`
  - `ExecStart=… python -m voice.worker start`
  - `KillSignal=SIGTERM`
  - `TimeoutStopSec=600`, so a stop waits for live calls to drain
- `lifecall-facility.service`: the same, with `AGENT_NAME=lifecall-facility` and `voice.facility_worker`.

## 8. Telephony check (laptop, once)
```powershell
uv run python scripts/setup_phone.py --check
```
- **Reuse the existing Twilio trunk** (Singapore edge) and the LiveKit outbound trunk if `--check` passes. Run without `--check` only if they are missing.
- **Twilio console checks:**
  - **Voice geographic permissions: India** enabled
  - **SMS geographic permissions: India** enabled
  - if the account is on trial, the builder's phone is a **verified caller ID**
- **LiveKit Cloud:** confirm the plan's concurrent agent-session limit is at least 11 *(verify)*.

## 9. Seed data (on the VM, once, then daily by itself)
```bash
cd /opt/lifecall/app && set -a && . /run/lifecall/env && set +a && .venv/bin/python -m scripts.refresh_directory --geocode
```
- **Expect** about 150 facilities across districts 902, 908 and 920, most with `geo_status = matched`.
- **Fix unmatched ones** in `data/overrides.yaml`.
- **After that**, the API's scheduler refreshes the directory at 06:00 IST every day.

## 10. Deploy, roll back, freeze

### 10.1 Deploy (laptop)
```powershell
./scripts/deploy.ps1
```
1. **`deploy.ps1` (laptop):**
   1. Refuses if the working tree is dirty or not pushed.
   2. Tags the commit `deploy-YYYYMMDD-HHMM` and pushes the tag.
   3. Runs `deploy_remote.sh <tag>` on the VM over IAP SSH.
2. **`deploy_remote.sh` (VM):**
   1. **Refuses if any call is live.** It asks `GET 127.0.0.1:8000/internal/active-calls`. The `-Force` switch overrides this; never use it during a demo.
   2. `git fetch --tags && git checkout <tag>`
   3. `uv pip install -r pyproject.toml` if `pyproject.toml` changed.
   4. `npm ci && npm run build` if `web/` changed.
   5. Restarts only the services whose code changed: `backend/` → api; `voice/` → both workers; secrets list → secrets and all.
   6. Health check: `/health`, the workers registered with LiveKit, and `/api/mode` shows test mode **ON**.
   7. **If the health check fails,** it checks out the previous tag (from `/opt/lifecall/DEPLOYED`) and restarts again.
   8. Writes the new tag to `/opt/lifecall/DEPLOYED`.

### 10.2 Roll back
```powershell
./scripts/deploy.ps1 -Tag deploy-YYYYMMDD-HHMM
```

### 10.3 Demo freeze (before recording, and before 6 Dec submission)
1. Tag the release `demo-final` and deploy it. **No deploys after this** until the video is recorded.
2. Take a disk snapshot:
```powershell
gcloud compute disks snapshot lifecall-vm --zone=asia-south1-a --snapshot-names=lifecall-demo-final
```
3. Run the smoke test (§11) twice.

## 11. Smoke test (after each deploy)
1. `https://<host>/health` → ok. The console loads and shows **TEST MODE ON**.
2. `uv run python -m evals.run --quick` on the laptop: one text scenario per language passes.
3. `uv run python scripts/call_me.py`: one real call to the builder's phone, and its outcome is verified.
4. One full request in the console: 6 calls start within 30 s, at least 2 are confirmed with quotes, the hold call goes out, and the SMS arrives.
5. Cloud Logging: filter `jsonPayload.request_id="<id>"` and check there are no errors.

## 12. Local development (laptop)
```powershell
uv venv --python 3.12
uv pip install -r pyproject.toml
npm --prefix web install
gcloud auth application-default login
```
Run each in its own terminal:
```powershell
uv run uvicorn backend.main:create_app --factory --port 8000
```
```powershell
$env:AGENT_NAME = "lifecall-caller-dev"; uv run python -m voice.worker dev
```
```powershell
$env:AGENT_NAME = "lifecall-facility-dev"; uv run python -m voice.facility_worker dev
```
```powershell
npm --prefix web run dev
```
- On the laptop, the back end dispatches to the `-dev` agent names (from `.env`), so laptop runs and the VM never take each other's calls.

## 14. Agent Engine (Sunday, 1.5 h, after the smoke tests pass)
1. **Enable and grant** (laptop):
   - Agent Engine is part of `aiplatform.googleapis.com`, which is already enabled.
   - Create a staging bucket: `gcloud storage buckets create gs://$P-agent-staging --location=asia-south1`.
   - Grant the Agent Engine service agent (`service-<project-number>@gcp-sa-aiplatform-re.iam.gserviceaccount.com`) `roles/aiplatform.user` *(verify the exact service agent name in the docs)*.
2. **Package:** `backend/agent/remote.py` holds the same `LlmAgent` and instruction. Its tools call `https://<host>/agent-api/<tool>` with `Authorization: Bearer $AGENT_API_TOKEN`. Requirements: `google-adk`, `httpx`.
3. **Deploy:** `uv run python scripts/deploy_agent_engine.py --project $P --region <region serving the model> --env AGENT_API_BASE=https://<host> --secret AGENT_API_TOKEN=agent-api-token`.
   - The script uses the Vertex AI SDK's Agent Engine `create` / `update` *(verify the current SDK call and region support)*.
   - It prints the resource name; store that in `config.yaml` as `agent.engine_resource`.
4. **Switch:** set `AGENT_RUNTIME=agent_engine` in the API unit. Restart only `lifecall-api` (no live calls) and run one smoke-test request.
5. **Fall back:** if anything fails, set `AGENT_RUNTIME=local` and restart the API. The demo keeps working with the in-process runner.

## 13. After judging
- Keep the VM running through the evaluation window (7–13 Dec).
- Then stop it:
```powershell
gcloud compute instances stop lifecall-vm --zone=asia-south1-a
```
- Delete the project once the results are out.
