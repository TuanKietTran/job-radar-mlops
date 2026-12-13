#!/usr/bin/env bash
# Deploy Project Radar to bourbon (tailnet-only). Lead-owned; safe to re-run.
# Usage: radar/deploy/bourbon/deploy.sh            # sync code, build, restart
#        RADAR_SRC=DIR deploy.sh                    # ship DIR/radar (a staged tree) instead of the working tree
#        radar/deploy/bourbon/deploy.sh --env      # also (re)write .env from ~/.config/model-proxy/model-proxy.json
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
radar_dir=$(cd "$here/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
ps() { # run PowerShell on bourbon
  local enc; enc=$(printf '%s' "$1" | iconv -t UTF-16LE | base64 -w0)
  ssh -o BatchMode=yes bourbon "powershell -NoProfile -EncodedCommand $enc" 2>&1 \
    | grep -v -e 'post-quantum' -e 'store now' -e 'openssh.com/pq' -e '^#< CLIXML' -e '^<Objs' || true
}
tar -C "${RADAR_SRC:-$radar_dir/..}" --exclude='__pycache__' --exclude='*.pyc' --exclude='*.db' --exclude='.env' \
    --exclude='radar/tests' --exclude='radar/deploy' -czf "$work/radar.tgz" radar
ps 'New-Item -ItemType Directory -Force D:\services\project-radar, D:\services\project-radar\dockercfg | Out-Null; Set-Content -Encoding ascii D:\services\project-radar\dockercfg\config.json '"'"'{"cliPluginsExtraDirs":["C:\\Program Files\\Rancher Desktop\\resources\\resources\\win32\\docker-cli-plugins"]}'"'"' '
scp -q -o BatchMode=yes "$work/radar.tgz" "$here/compose.yml" "$here/cloudflared.yml" bourbon:D:/services/project-radar/
if [[ "${1:-}" == "--env" ]]; then
  # Ship the Model proxy config file as-is (read-only mount); no key is parsed or written to .env.
  ps 'New-Item -ItemType Directory -Force D:\services\project-radar\model | Out-Null'
  scp -q -o BatchMode=yes "$HOME/.config/model-proxy/model-proxy.json" bourbon:D:/services/project-radar/model/model-proxy.json
  printf 'MODEL_NAME=model\n' > "$work/.env"
  scp -q -o BatchMode=yes "$work/.env" bourbon:D:/services/project-radar/.env
fi
# Credential-store key: created once on bourbon, kept outside the data volume, never overwritten
# (losing it makes stored sessions unreadable; the owner then re-captures them).
if ps 'if (Test-Path D:\services\project-radar\.env.vault) { "vault-present" } else { "vault-missing" }' | grep -q vault-missing; then
  "$radar_dir/../.venv/bin/python" -c 'from cryptography.fernet import Fernet; print("RADAR_VAULT_KEY=" + Fernet.generate_key().decode())' > "$work/.env.vault"
  scp -q -o BatchMode=yes "$work/.env.vault" bourbon:D:/services/project-radar/.env.vault
  echo "bourbon: created .env.vault"
fi
ps '$ErrorActionPreference="Continue"; Set-Location D:\services\project-radar
if (Test-Path radar) { Remove-Item -Recurse -Force radar }
tar -xzf radar.tgz; Remove-Item radar.tgz
$env:DOCKER_CONFIG="D:\services\project-radar\dockercfg"
docker compose -f compose.yml up -d --build 2>&1 | Select-Object -Last 8
docker compose -f compose.yml ps --format "{{.Service}} {{.State}} {{.Status}}"'
for i in $(seq 1 20); do
  if ps 'try { (Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8795/api/health -TimeoutSec 5).Content } catch { "down" }' | grep -q '"status":"ok"'; then
    echo "bourbon: api healthy"; exit 0; fi
  sleep 5
done
echo "bourbon: api not healthy after 100s" >&2; exit 1
