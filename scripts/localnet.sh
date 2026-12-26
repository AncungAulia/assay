#!/usr/bin/env bash
# Start a local subtensor chain in Docker (adapted from the Track 1 starter kit, MIT).
#   FAST_BLOCKS=1 (default): 0.25 s blocks.  FAST_BLOCKS=0: real 12 s blocks.
#   TAG=devnet|testnet|main
set -euo pipefail
NAME="${LOCALNET_NAME:-bt-localnet}"
TAG="${TAG:-devnet}"
FAST="True"; [[ "${FAST_BLOCKS:-1}" == "0" ]] && FAST="False"
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" -p 9944:9944 -p 9945:9945 "ghcr.io/raofoundation/subtensor-localnet:${TAG}" "$FAST" >/dev/null
echo "localnet '$NAME' starting on ws://127.0.0.1:9944 (fast_blocks=$FAST)"
for _ in $(seq 1 60); do
  if btcli query is-fast-blocks --network local >/dev/null 2>&1; then echo "chain is up"; exit 0; fi
  sleep 2
done
echo "chain did not come up; check: docker logs $NAME" >&2; exit 1
