#!/usr/bin/env bash
# One-time hardening + prerequisites for the validator VPS (Ubuntu 24.04, Docker preinstalled).
# Run as root ON THE VPS after your SSH key works:  bash vps_bootstrap.sh <ssh_port>
set -euo pipefail
PORT="${1:-22}"

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv python3-pip git rsync ufw ca-certificates curl >/dev/null
command -v docker >/dev/null || { curl -fsSL https://get.docker.com | sh; }

# unprivileged service user that may use docker; same SSH key as root
id assay >/dev/null 2>&1 || useradd -m -s /bin/bash assay
usermod -aG docker assay
install -d -m 700 -o assay -g assay /home/assay/.ssh
install -m 600 -o assay -g assay /root/.ssh/authorized_keys /home/assay/.ssh/authorized_keys

# firewall: only SSH in; the validator needs outbound connections only
ufw allow "${PORT}/tcp" >/dev/null
ufw --force enable >/dev/null

# key-only SSH (00- so it is read before provider files like 00-vpsmurah.conf; first value wins)
rm -f /etc/ssh/sshd_config.d/10-assay.conf
cat > /etc/ssh/sshd_config.d/00-assay.conf <<CONF
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
CONF
systemctl reload ssh 2>/dev/null || systemctl reload sshd

echo "bootstrap ok: user assay (docker), ufw allows ${PORT}/tcp, password login off"
