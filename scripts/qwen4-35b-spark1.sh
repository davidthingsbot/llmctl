#!/bin/bash
# Qwen4-35B-A3B-FP8 on dw-spark1 alone, driven from dw-spark0: MiaAI-Lab/Qwen4-35B-FP8-DGX-Spark (TensorFold, DFlash2) run on
# the peer, so dw-spark0's unified memory stays free. Same shape as flashnext-nvfp4-spark1.sh.
#
# The container listens only on dw-spark1's fabric address (10.100.100.11:18305) and needs the API key. This script relays
# dw-spark0's --port to it with socat on all interfaces, so llmctl's health probe, Hermes (127.0.0.1) and open-webui (the
# LAN address) reach it like a local model.
#
# Peer prerequisites (prepared 2026-12-09): image tensorfold-qwen4:9d5ad0d, ~/models/hf/Qwen4-35B-A3B-{FP8,Dflash2}, and the
# checkout ~/work/qwen4-35b-spark with two local edits to start.sh: --restart no (an OOM must not loop) and a wait on
# /health (with a key, /v1/models answers 401).
#
# Thinking is on by default: on the 2026-12-09 battery it scored 402 work / 298 reasoning with it, 368 / 234 without.
# ALIASES: extra model names the server answers to, for clients that still ask for the model this one replaced (Kina).
# The container is named vllm_node so llmctl's generated teardown removes it on the peer.
set -uo pipefail
PEER=10.100.100.11; PEER_PORT=18305
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=5 -o ServerAliveInterval=15 "$PEER")
PORT_HOST=19435; NAME=qwen4-35b-spark1; KEY=""
while (($#)); do case "$1" in
  --port) PORT_HOST="$2"; shift 2;; --served-model-name) NAME="$2"; shift 2;; --api-key) KEY="$2"; shift 2;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$KEY" ] || { echo "--api-key is required" >&2; exit 2; }

# The recipe mounts HF_CACHE at /huggingface; here it is a folder that holds only the key file.
printf '%s\n' "$KEY" | "${SSH[@]}" 'umask 077; mkdir -p ~/.cache/qwen4-serve && cat > ~/.cache/qwen4-serve/api-key' || exit 1
args="--api-key-file /huggingface/api-key"
for a in ${ALIASES-qwen38-flash-next-spark1}; do args+=" --alias $a"; done
remote_env=$(printf 'CONTAINER_NAME=vllm_node IMAGE=tensorfold-qwen4:9d5ad0d SERVED_NAME=%q HOST=%q PORT=%q CONTEXT=%q PARALLEL=%q PROMPT_CACHE_GIB=%q MEMORY_RESERVE_GIB=%q MAX_TOKENS=32768 DROP_CACHES=0 WAIT_TIMEOUT=1500' \
  "$NAME" "$PEER" "$PEER_PORT" "${MAX_LEN:-1048576}" "${MAX_SEQS:-16}" "${CACHE_GIB:-16}" "${RESERVE_GIB:-24}")
trap '"${SSH[@]}" "docker rm -f vllm_node" >/dev/null 2>&1' EXIT
"${SSH[@]}" "docker rm -f vllm_node >/dev/null 2>&1; cd ~/work/qwen4-35b-spark && HF_CACHE=\$HOME/.cache/qwen4-serve MODEL_DIR=\$HOME/models/hf/Qwen4-35B-A3B-FP8 DFLASH_DIR=\$HOME/models/hf/Qwen4-35B-A3B-Dflash2 $remote_env ./start.sh $args" || exit 1

socat TCP-LISTEN:"$PORT_HOST",fork,reuseaddr TCP:"$PEER:$PEER_PORT" &
relay=$!
trap 'kill $relay 2>/dev/null; "${SSH[@]}" "docker rm -f vllm_node" >/dev/null 2>&1' TERM INT EXIT
"${SSH[@]}" "docker logs -f vllm_node" &
"${SSH[@]}" "docker wait vllm_node"
