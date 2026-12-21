#!/usr/bin/env bash
# Helper to configure SSH reverse tunnel on a VPS for Spacelink remote access.
# Usage: ./setup_vps_and_iphone.sh <vps_host> [ssh_port]
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
VPS_HOST="${1:-${SPACELINK_VPS_HOST:-}}"
SSH_PORT="${2:-22}"
if [[ -z "$VPS_HOST" ]]; then
  echo "Usage: $0 <vps_ip_or_host> [ssh_port]"
  exit 1
fi

echo "=== [1/3] Pushing SSH public key to root@${VPS_HOST}:${SSH_PORT} ==="
ssh-copy-id -i ~/.ssh/id_ed25519_spacelink -p "$SSH_PORT" "root@${VPS_HOST}"

echo "=== [2/3] Configuring VPS sshd GatewayPorts + firewall port 18765 ==="
ssh -i ~/.ssh/id_ed25519_spacelink -p "$SSH_PORT" "root@${VPS_HOST}" '
set -e
printf "GatewayPorts clientspecified\nAllowTcpForwarding yes\n" > /etc/ssh/sshd_config.d/99-spacelink.conf
sshd -t && (systemctl reload ssh || systemctl reload sshd || service ssh reload)
ufw allow 18765/tcp 2>/dev/null || true
echo "VPS sshd & port 18765 configured OK"
'

echo "=== [3/3] Provisioning Auth Token + VPS to Spacelink over USB ==="
"$ROOT/host/.venv/bin/python" "$ROOT/host/provision_remote.py" --vps "${VPS_HOST}:18765"
echo "Done! Start spacelink-tunnel.service on Linux or ssh -N -R 0.0.0.0:18765:127.0.0.1:18765 root@${VPS_HOST} -p ${SSH_PORT}."
