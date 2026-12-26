#!/usr/bin/env bash
# Ship the current commit + validator hotkey to the VPS and (re)start the service.
# Run from the repo root in WSL:  scripts/vps_deploy.sh <host> <ssh_port>
# Only the HOTKEY and coldkeypub.txt leave this machine; the coldkey stays here.
set -euo pipefail
HOST="$1"; PORT="${2:-22}"
KEY="${SSH_KEY:-$HOME/.ssh/assay_vps}"
WALLET="${BT_WALLET:-hackathon}"; HOTKEY="${BT_WALLET_HOTKEY:-default}"
NETUID="${NETUID:-743}"
WORLD="${WORLD:-live}"   # live = real prices + real third-party APIs; sim = deterministic fake market
SSH="ssh -i $KEY -p $PORT -o StrictHostKeyChecking=accept-new"
W="$HOME/.bittensor/wallets/$WALLET"

echo "== code ($(git rev-parse --short HEAD))"
$SSH assay@"$HOST" 'mkdir -p ~/assay-subnet && find ~/assay-subnet -mindepth 1 -maxdepth 1 ! -name .state ! -name evidence -exec rm -rf {} +'
git archive HEAD -- . ':(exclude)evidence' | $SSH assay@"$HOST" 'tar -x -C ~/assay-subnet'
# evidence lives on the VPS once it runs there (pull it back with scripts/vps_pull_evidence.sh);
# seed it from this repo only on the first deploy so INDEX.md is never overwritten
if ! $SSH assay@"$HOST" "test -d ~/assay-subnet/evidence/testnet-$NETUID"; then
  rsync -a -e "$SSH" evidence/ assay@"$HOST":assay-subnet/evidence/
fi

echo "== venv"
$SSH assay@"$HOST" 'test -x ~/.venv/bin/python || python3 -m venv ~/.venv; ~/.venv/bin/pip install -q --upgrade pip; ~/.venv/bin/pip install -q -e ~/assay-subnet'

echo "== validator hotkey only"
$SSH assay@"$HOST" "mkdir -p ~/.bittensor/wallets/$WALLET/hotkeys && chmod -R go-rwx ~/.bittensor"
scp -q -i "$KEY" -P "$PORT" "$W/coldkeypub.txt" assay@"$HOST":".bittensor/wallets/$WALLET/coldkeypub.txt"
scp -q -i "$KEY" -P "$PORT" "$W/hotkeys/$HOTKEY" assay@"$HOST":".bittensor/wallets/$WALLET/hotkeys/$HOTKEY"

echo "== state (first deploy only: first_seen + round reports, so the VPS continues this history)"
# never overwrite the VPS's own, newer state on later deploys
if [ -d .state/testnet ] && ! $SSH assay@"$HOST" "test -f ~/assay-subnet/.state/testnet/first_seen.json"; then
  $SSH assay@"$HOST" 'mkdir -p ~/assay-subnet/.state/testnet'
  rsync -a -e "$SSH" --exclude hunters --exclude proxy .state/testnet/ assay@"$HOST":assay-subnet/.state/testnet/
fi

echo "== env + service"
$SSH assay@"$HOST" "cat > ~/validator.env <<ENV
BT_NETWORK=test
NETUID=$NETUID
BT_WALLET=$WALLET
BT_WALLET_HOTKEY=$HOTKEY
ROUND_BLOCKS=360
STATE_DIR=.state/testnet
EVIDENCE_DIR=evidence/testnet-$NETUID
WORLD=$WORLD
ENV"
$SSH root@"$HOST" 'install -m 644 /home/assay/assay-subnet/deploy/assay-validator.service /etc/systemd/system/ && systemctl daemon-reload && systemctl enable -q assay-validator && systemctl restart assay-validator && sleep 5 && systemctl --no-pager -l status assay-validator | head -15'
