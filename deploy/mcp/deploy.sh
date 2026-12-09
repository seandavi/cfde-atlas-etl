#!/usr/bin/env bash
# Write deploy/mcp/.env from GCP Secret Manager and (re)build the MCP server. Run on onclappc02.
set -euo pipefail
cd "$(dirname "$0")"
pw=$(gcloud secrets versions access latest --secret cfde-atlas-mcp-ro-db-password-onclappc02 --project cdsci-infra)
pw_enc=$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$pw")
umask 077
printf 'MCP_DATABASE_URL=postgresql://cfde_atlas_mcp_ro:%s@pg_main:5432/cfde_atlas_dev\n' "$pw_enc" > .env
docker compose up -d --build
