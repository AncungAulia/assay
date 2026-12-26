#!/usr/bin/env bash
# Copy the validator's round reports and the proxy logs of every run from the VPS into
# evidence/testnet-<netuid>/ (logs gzipped), then rebuild ROUNDS.md and verify every round.
# Run from the repo root in WSL:  scripts/vps_pull_rounds.sh <host> <ssh_port>
set -euo pipefail
HOST="$1"; PORT="${2:-22}"; KEY="${SSH_KEY:-$HOME/.ssh/assay_vps}"; NETUID="${NETUID:-743}"
OUT="evidence/testnet-$NETUID"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
ssh -i "$KEY" -p "$PORT" assay@"$HOST" 'cd ~/assay-subnet/.state/testnet && tar czf - rounds proxy' < /dev/null | tar xzf - -C "$TMP"
mkdir -p "$OUT/rounds" "$OUT/proxy"
cp "$TMP"/rounds/*.json "$OUT/rounds/"
for f in "$TMP"/proxy/*.jsonl; do
  g="$OUT/proxy/$(basename "$f").gz"
  gzip -9 -n -c "$f" > "$g"  # -n: same bytes every time, so unchanged logs stay unchanged in git
done
echo "rounds: $(ls "$OUT/rounds" | wc -l), proxy logs: $(ls "$OUT/proxy" | wc -l)"
python scripts/rounds_summary.py "$OUT" > /dev/null
python -m assay.verify "$OUT/rounds" --logs "$OUT/proxy" | tail -1
