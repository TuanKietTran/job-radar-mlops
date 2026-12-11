#!/usr/bin/env bash
# Publish Project Radar at https://radar.mashallow.cloud (owner-run, one time).
# Reuses the existing Cloudflare tunnel "jobradar" (DNS record already exists),
# writes its credentials on bourbon only, and installs NSSM service "radar-tunnel".
# Undo: ssh bourbon, then `nssm stop radar-tunnel` and `nssm remove radar-tunnel confirm`.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
scp -q -o BatchMode=yes "$here/cloudflared.yml" bourbon:D:/services/project-radar/cloudflared.yml
read -r -d '' script <<'PS' || true
$ErrorActionPreference='Continue'; $ProgressPreference='SilentlyContinue'
$cf='C:\Program Files (x86)\cloudflared\cloudflared.exe'; $n='D:\services\llama-swap\nssm-2.24\win64\nssm.exe'
$d='D:\services\project-radar'
New-Item -ItemType Directory -Force "$d\secrets","$d\logs" | Out-Null
& $cf tunnel token --cred-file "$d\secrets\tunnel.json" jobradar 2>&1 | Out-Null
"creds written: " + (Test-Path "$d\secrets\tunnel.json")
icacls "$d\secrets" /inheritance:r /grant:r "SYSTEM:(OI)(CI)F" "Administrators:(OI)(CI)F" | Out-Null
& $cf tunnel --config "$d\cloudflared.yml" ingress validate 2>&1 | Select -Last 1
& $n install radar-tunnel $cf 2>&1 | Out-Null
& $n set radar-tunnel AppParameters "tunnel --config `"$d\cloudflared.yml`" run" | Out-Null
& $n set radar-tunnel AppDirectory $d | Out-Null
& $n set radar-tunnel AppStdout "$d\logs\radar-tunnel.log" | Out-Null
& $n set radar-tunnel AppStderr "$d\logs\radar-tunnel.log" | Out-Null
& $n set radar-tunnel Start SERVICE_AUTO_START | Out-Null
& $n start radar-tunnel 2>&1 | Out-Null
Start-Sleep 8
"service: " + (Get-Service radar-tunnel).Status
PS
enc=$(printf '%s' "$script" | iconv -t UTF-16LE | base64 -w0)
ssh -o BatchMode=yes bourbon "powershell -NoProfile -EncodedCommand $enc" 2>&1 | tr -d '\000' \
  | grep -a -v -e 'post-quantum' -e 'store now' -e 'openssh.com/pq' -e '^#< CLIXML' -e '^<Objs' || true
sleep 5
curl -s -m 20 https://radar.mashallow.cloud/api/health && echo && echo "public: https://radar.mashallow.cloud"
