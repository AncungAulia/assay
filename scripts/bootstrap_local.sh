#!/usr/bin/env bash
# One-shot local Assay subnet: wallets -> funding -> subnet -> hyperparams -> miners.
# Adapted from the Track 1 starter kit (MIT). Differences: more retries with a
# visible error, and commit_reveal_period is raised so weights work on fast blocks
# (see research/spike-v11.md). Throwaway wallets live in ~/.assay-localnet/wallets.
set -euo pipefail
cd "$(dirname "$0")/.."

WP="${BT_WALLET_PATH:-$HOME/.assay-localnet/wallets}"  # Linux FS: NTFS mounts break key file permissions
NET="${BT_NETWORK:-local}"
N_MINERS="${N_MINERS:-3}"
ALICE_SEED=0xe5be9a5092b81bca64be81d212e7f2f9eba183bb7a90954f7b76361f6edb5c0a  # public dev key, localnet only

bt() { btcli "$@" --network "$NET" --wallet-path "$WP"; }
# Retry a command until it succeeds; print the last error if it never does.
retry() {
  local out t
  for t in $(seq 1 15); do
    if out=$("$@" 2>&1) && ! grep -qi "^error\|error\[" <<<"$out"; then return 0; fi
    sleep 2
  done
  echo "    gave up after 15 tries: $(grep -i -m1 error <<<"$out")" >&2; return 1
}
registered() { bt query metagraph --netuid "$NETUID" --json 2>/dev/null | python3 -c "import json,sys;print(sys.argv[1] in json.load(sys.stdin)['hotkeys'])" "$1" | grep -q True; }
ss58() { python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['ss58Address'])" "$1"; }

echo "==> wallets in $WP"
[[ -f "$WP/alice/coldkey" ]] || btcli wallet regen-coldkey -w alice --no-password --seed "$ALICE_SEED" --wallet-path "$WP" >/dev/null 2>&1
[[ -f "$WP/owner/coldkey" ]] || btcli wallet create -w owner -H validator --no-password --wallet-path "$WP" </dev/null >/dev/null
[[ -f "$WP/miners/coldkey" ]] || btcli wallet create -w miners -H m1 --no-password --wallet-path "$WP" </dev/null >/dev/null
for i in $(seq 1 "$N_MINERS"); do
  [[ -f "$WP/miners/hotkeys/m$i" ]] || btcli wallet new-hotkey -w miners -H "m$i" --wallet-path "$WP" </dev/null >/dev/null
done

[[ -f .env.local ]] && source .env.local
NETUID="${NETUID:-}"
if [[ -z "$NETUID" ]]; then
  echo "==> funding owner + miners from alice"
  retry bt tx transfer --dest "$(ss58 "$WP/owner/coldkeypub.txt")" --amount-tao 2000 -w alice -y
  retry bt tx transfer --dest "$(ss58 "$WP/miners/coldkeypub.txt")" --amount-tao 200 -w alice -y
  echo "==> registering subnet (owner hotkey = UID 0 = our validator)"
  OUT=$(bt tx register-subnet -w owner -H validator -y --json)
  NETUID=$(python3 -c "import json,sys;print(json.loads(sys.argv[1])['data']['netuid'])" "$OUT")
  echo "    netuid = $NETUID"
  bt tx start-call --netuid "$NETUID" -w owner -H validator -y >/dev/null 2>&1 || true
else
  echo "==> reusing NETUID=$NETUID"
fi

echo "==> hyperparams: commit_reveal_period=30 (fast blocks need a longer reveal window)"
retry bt hparams set --netuid "$NETUID" --name commit_reveal_period --value 30 -w owner -H validator -y

echo "==> registering $N_MINERS miners (separate coldkey: owner-hotkey miner emission is burned)"
for i in $(seq 1 "$N_MINERS"); do
  HK=$(ss58 "$WP/miners/hotkeys/m${i}pub.txt")
  if registered "$HK"; then echo "    m$i already registered"; continue; fi
  retry bt tx burned-register --netuid "$NETUID" -w miners -H "m$i" -y && echo "    m$i registered"
done

cat > .env.local <<EOT
BT_NETWORK=$NET
NETUID=$NETUID
BT_WALLET_PATH="$WP"
ROUND_BLOCKS=40
EOT
echo "==> done (.env.local written)"
bt query metagraph --netuid "$NETUID" 2>/dev/null | grep -E "num_uids|block " || true
