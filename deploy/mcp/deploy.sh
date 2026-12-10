#!/usr/bin/env bash
# Write deploy/mcp/.env from GCP Secret Manager and (re)build the MCP server. Run on onclappc02.
#
# Telemetry (#133) goes to OTEL_EXPORTER_OTLP_ENDPOINT (default Honeycomb US, https://api.honeycomb.io);
# OTEL_EXPORTER_OTLP_ENDPOINT= deploy/mcp/deploy.sh (set but empty) turns it off.
# The ingest key comes from the GSM secret $OTEL_KEY_SECRET (default cfde-mcp-otel-ingest-key),
# sent as header $OTEL_KEY_HEADER (default x-honeycomb-team).
set -euo pipefail
cd "$(dirname "$0")"
GSM_PROJECT=cdsci-infra
secret() { gcloud secrets versions access latest --secret "$1" --project "$GSM_PROJECT"; }
urlenc() { python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"; }

pw_enc=$(urlenc "$(secret cfde-atlas-mcp-ro-db-password-onclappc02)")
otel=""
OTEL_EXPORTER_OTLP_ENDPOINT=${OTEL_EXPORTER_OTLP_ENDPOINT-https://api.honeycomb.io}
if [[ -n "$OTEL_EXPORTER_OTLP_ENDPOINT" ]]; then
  key_enc=$(urlenc "$(secret "${OTEL_KEY_SECRET:-cfde-mcp-otel-ingest-key}")")
  otel="OTEL_EXPORTER_OTLP_ENDPOINT=${OTEL_EXPORTER_OTLP_ENDPOINT}
OTEL_EXPORTER_OTLP_HEADERS=${OTEL_KEY_HEADER:-x-honeycomb-team}=${key_enc}
OTEL_SERVICE_NAME=cfde-atlas-mcp
OTEL_RESOURCE_ATTRIBUTES=deployment.environment=prod,service.namespace=cfde
"
fi
umask 077
{
  printf 'MCP_DATABASE_URL=postgresql://cfde_atlas_mcp_ro:%s@pg_main:5432/cfde_atlas_dev\n' "$pw_enc"
  printf '%s' "$otel"
} > .env
docker compose up -d --build
