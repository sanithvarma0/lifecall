"""On the VM: write LifeCall's secrets from Secret Manager to an env file in tmpfs.

Run by `lifecall-secrets.service` (DEPLOYMENT.md, section 7.2). The file is created with
mode 600 and read by the other units through `EnvironmentFile=`. Never prints a value.

    python -m scripts.load_secrets --out /run/lifecall/env
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from google.api_core import exceptions
from google.cloud import secretmanager

from scripts.push_secrets import SECRETS


def project_id() -> str:
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if project:
        return project
    import google.auth  # the VM's own project, from the metadata server

    return google.auth.default()[1] or ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--project", default=None)
    args = parser.parse_args()

    project = args.project or project_id()
    client = secretmanager.SecretManagerServiceClient()
    lines, missing = [], []
    for secret_id, var in SECRETS.items():
        try:
            version = client.access_secret_version(
                name=f"projects/{project}/secrets/{secret_id}/versions/latest")
        except exceptions.NotFound:
            missing.append(secret_id)
            continue
        value = version.payload.data.decode("utf-8")
        if "\n" in value:
            raise SystemExit(f"{secret_id} contains a line break; refusing to write it")
        lines.append(f"{var}={value}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Wrote {len(lines)} secrets to {args.out}"
          + (f"; not in Secret Manager: {', '.join(missing)}" if missing else ""))


if __name__ == "__main__":
    main()
