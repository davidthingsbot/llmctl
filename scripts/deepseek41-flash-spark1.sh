#!/bin/bash
# DeepSeek-V4.1-Flash-1214 EXL3 1.55bpw on dw-spark1 alone, driven from dw-spark0: MiaAI-Lab/DeepSeek-V4.1-Flash-1214-One-DGX-Spark
# (TensorFold, DSpark drafts, native vision) run on the peer. Same shape as glm53-flash-spark1.sh. It needs all of dw-spark1:
# no other model, large copy or build may run there.
#
# The container listens only on dw-spark1's fabric address (10.100.100.11:18306) and needs the API key. This script relays
# dw-spark0's --port to it with socat on all interfaces, so llmctl's health probe, Hermes (127.0.0.1) and open-webui (the
# LAN address) reach it like a local model.
#
# 512K, not the recipe's 1M: 1M needs spark-attic (a root daemon that lends the ~2 GiB display carveout), which is not
# installed; its release has no build for dw-spark1's driver 580.173.02. With it: MAX_LEN=1048576 ATTIC=1, then --prepare.
#
#   deepseek41-flash-spark1.sh --prepare   once per window size: pack the Engram tables (~190 GiB) and compile the kernels on
#                                          the peer. Run it while no tightly fitting model is up there.
#
# Peer prerequisites (prepared 2026-12-22): the checkout ~/work/deepseek41-1214-spark, branch image-routing-fix (b08c320 plus
# the two-Spark recipe's patch 0081, without which images are misread), its image, and
# ~/models/hf/DeepSeek-V4.1-Flash-1214-{One-DGX-Spark,engram}. The recipe's memory guard kills the container when
# MemAvailable stays under 1.5 GiB for 4 s or touches 1 GiB.
# The container is named vllm_node so llmctl's generated teardown removes it on the peer.
set -uo pipefail
PEER=10.100.100.11; PEER_PORT=18306
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=5 -o ServerAliveInterval=15 "$PEER")
PORT_HOST=19446; NAME=deepseek41-flash-spark1; KEY=""; PREPARE=0
while (($#)); do case "$1" in
  --prepare) PREPARE=1; shift;;
  --port) PORT_HOST="$2"; shift 2;; --served-model-name) NAME="$2"; shift 2;; --api-key) KEY="$2"; shift 2;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done

# One set of settings for --prepare and for serving: the compiled kernels depend on them.
remote_env=$(printf 'TP=1 CONTAINER_NAME=vllm_node SERVED_NAME=%q HOST=%q PORT=%q CONTEXT=%q POOL_TOKENS=%q PARALLEL=%q ATTIC=%q AUTO_DOWNLOAD=0 API_KEY=1' \
  "$NAME" "$PEER" "$PEER_PORT" "${MAX_LEN:-524288}" "${MAX_LEN:-524288}" "${MAX_SEQS:-4}" "${ATTIC:-0}")
remote="cd ~/work/deepseek41-1214-spark && API_KEY_FILE=\$HOME/.cache/ds41-serve/api-key MODEL_DIR=\$HOME/models/hf/DeepSeek-V4.1-Flash-1214-One-DGX-Spark ENGRAM_SOURCE_DIR=\$HOME/models/hf/DeepSeek-V4.1-Flash-1214-engram $remote_env"
if ((PREPARE)); then exec "${SSH[@]}" "$remote ./scripts/prepare-tp1.sh"; fi

[ -n "$KEY" ] || { echo "--api-key is required" >&2; exit 2; }
# The key crosses on stdin, not on a command line.
printf '%s\n' "$KEY" | "${SSH[@]}" 'umask 077; mkdir -p ~/.cache/ds41-serve && cat > ~/.cache/ds41-serve/api-key' || exit 1
trap '"${SSH[@]}" "docker rm -f vllm_node" >/dev/null 2>&1' EXIT
"${SSH[@]}" "docker rm -f vllm_node >/dev/null 2>&1; $remote ./start.sh" || exit 1

socat TCP-LISTEN:"$PORT_HOST",fork,reuseaddr TCP:"$PEER:$PEER_PORT" &
relay=$!
trap 'kill $relay 2>/dev/null; "${SSH[@]}" "docker rm -f vllm_node" >/dev/null 2>&1' TERM INT EXIT
"${SSH[@]}" "docker logs -f vllm_node" &
"${SSH[@]}" "docker wait vllm_node"
