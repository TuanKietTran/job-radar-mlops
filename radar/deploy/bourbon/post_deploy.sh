#!/usr/bin/env bash
# Post-deploy checks for Project Radar on bourbon (tailnet-only). Lead-owned; safe to re-run.
# Usage: radar/deploy/bourbon/post_deploy.sh
# Read-only except the idempotent live-source seed: existing sources are skipped, none duplicated.
# Requires ssh bourbon (BatchMode) and the api on 127.0.0.1:8795.
set -euo pipefail
ps() { # run PowerShell on bourbon (same helper as deploy.sh)
  local enc; enc=$(printf '%s' "$1" | iconv -t UTF-16LE | base64 -w0)
  ssh -o BatchMode=yes bourbon "powershell -NoProfile -EncodedCommand $enc" 2>&1 \
    | grep -v -e 'post-quantum' -e 'store now' -e 'openssh.com/pq' -e '^#< CLIXML' -e '^<Objs' || true
}
echo 'bourbon: compose services'
ps 'Set-Location D:\services\project-radar; $env:DOCKER_CONFIG="D:\services\project-radar\dockercfg"; docker compose -f compose.yml ps --format "{{.Service}} {{.State}} {{.Status}}"'
echo 'bourbon: seed live sources (idempotent)'
ps 'Set-Location D:\services\project-radar; $env:DOCKER_CONFIG="D:\services\project-radar\dockercfg"; docker compose -f compose.yml exec -T api python -m radar sources seed-live'
echo 'bourbon: api health'
if ps 'try { (Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8795/api/health -TimeoutSec 5).Content } catch { "down" }' | grep -q '"status":"ok"'; then
  echo 'bourbon: api healthy'
else
  echo 'bourbon: api not healthy' >&2; exit 1
fi
echo 'bourbon: opportunities'
opp=$(ps 'try { $r = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8795/api/opportunities?limit=1" -TimeoutSec 10; $r.StatusCode; $r.Content } catch { $_.Exception.Response.StatusCode.value__ }')
echo "$opp"
if printf '%s' "$opp" | grep -q '"total":'; then
  echo "bourbon: opportunities api ok, total=$(printf '%s' "$opp" | grep -o '"total":[0-9]*' | head -1)"
elif printf '%s' "$opp" | grep -q '^401'; then
  echo 'bourbon: opportunities api auth-enforced (401); counting via radar status'
  count=$(ps 'Set-Location D:\services\project-radar; $env:DOCKER_CONFIG="D:\services\project-radar\dockercfg"; docker compose -f compose.yml exec -T api python -m radar status' | grep '^opportunities: ')
  echo "bourbon: $count"
else
  echo 'bourbon: opportunities check failed' >&2; exit 1
fi
echo 'bourbon: post-deploy checks passed'
