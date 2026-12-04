"""Copy LifeCall's secrets from the laptop's .env into Secret Manager (DEPLOYMENT.md, section 4).

Creates each secret if it is missing and adds a new version only when the value changed.
Never prints a value: only the secret's name and what happened to it.

    uv run python -m scripts.push_secrets --project lifecall-hack-0412
"""

from __future__ import annotations

import argparse

from dotenv import dotenv_values
from google.api_core import exceptions
from google.cloud import secretmanager

from backend.settings import ROOT

# Secret Manager name -> environment variable name (DEPLOYMENT.md, section 4.1).
SECRETS = {
    "livekit-url": "LIVEKIT_URL",
    "livekit-api-key": "LIVEKIT_API_KEY",
    "livekit-api-secret": "LIVEKIT_API_SECRET",
    "livekit-sip-outbound-trunk-id": "LIVEKIT_SIP_OUTBOUND_TRUNK_ID",
    "twilio-account-sid": "TWILIO_ACCOUNT_SID",
    "twilio-auth-token": "TWILIO_AUTH_TOKEN",
    "twilio-from-number": "TWILIO_PHONE_NUMBER",
    "maps-api-key": "GOOGLE_MAPS_API_KEY",
    "eka-client-id": "EKA_CLIENT_ID",
    "eka-client-secret": "EKA_CLIENT_SECRET",
    "sarvam-api-key": "SARVAM_API_KEY",
    "test-mode-pin": "TEST_MODE_PIN",
    "internal-api-token": "INTERNAL_API_TOKEN",
    "agent-api-token": "AGENT_API_TOKEN",
    "demo-route-phone": "DEMO_ROUTE_PHONE",
    "allowed-numbers": "ALLOWED_NUMBERS",
}


def clean(value: str | None) -> str:
    """The same rule as settings._env: a trailing `# comment` is not part of the value."""
    return (value or "").split("#", 1)[0].strip()


def latest(client: secretmanager.SecretManagerServiceClient, name: str) -> str | None:
    try:
        return client.access_secret_version(name=f"{name}/versions/latest").payload.data.decode("utf-8")
    except exceptions.NotFound:
        return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    args = parser.parse_args()

    env = dotenv_values(ROOT / ".env")
    client = secretmanager.SecretManagerServiceClient()
    parent = f"projects/{args.project}"
    for secret_id, var in SECRETS.items():
        value = clean(env.get(var))
        if not value:
            print(f"{secret_id:32} skipped ({var} is empty in .env)")
            continue
        name = f"{parent}/secrets/{secret_id}"
        try:
            client.create_secret(parent=parent, secret_id=secret_id,
                                 secret={"replication": {"automatic": {}}})
            created = True
        except exceptions.AlreadyExists:
            created = False
        if not created and latest(client, name) == value:
            print(f"{secret_id:32} unchanged")
            continue
        client.add_secret_version(parent=name, payload={"data": value.encode("utf-8")})
        print(f"{secret_id:32} {'created' if created else 'updated'}")


if __name__ == "__main__":
    main()
