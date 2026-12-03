#!/bin/bash
# Qwen3.8-Flash-Next NVFP4 (RadixArk) on dw-spark1 ALONE, driven from dw-spark0: the same blazux image and
# serve.sh as flashnext-nvfp4-single.sh, run on the peer so dw-spark0's unified memory stays free for speech
# and other GPU work (the reason the single-Spark run was rejected on dw-spark0 on 2026-12-02).
#
# The container publishes only on dw-spark1's fabric address (10.100.100.11:18302). This script relays
# dw-spark0's --port to it with socat on all interfaces, so llmctl's health probe (127.0.0.1), Hermes
# (127.0.0.1) and open-webui (the LAN address) reach it exactly as they reach a local model.
#
# Peer prerequisites (prepared 2026-12-03): image qwen38-flash-dgx (docker save | docker load from dw-spark0),
# ~/src/qwen3.8-Flash-DGX, and ~/models/hfcache — a hardlink view of ~/models/hf/Qwen3.8-Flash-Next-NVFP4 in
# the HF cache layout serve.sh expects.
#
# llmctl appends --served-model-name/--port/--api-key: they go to vLLM via EXTRA (last occurrence wins);
# --port is this box's relay port. Thinking is off by default, as for qwen38-27b-nvfp4 (a client that
# sends enable_thinking=true still gets it; --reasoning-parser qwen3 from serve.sh splits it out).
# The container is named vllm_node so llmctl's generated teardown removes it on the peer.
set -uo pipefail
PEER=10.100.100.11; PEER_PORT=18302
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=5 -o ServerAliveInterval=15 "$PEER")
PORT_HOST=8002; EXTRA_ARGS=('--default-chat-template-kwargs' '{"enable_thinking":false}')
while (($#)); do case "$1" in --port) PORT_HOST="$2"; EXTRA_ARGS+=("$1" "8000"); shift 2;; *) EXTRA_ARGS+=("$1"); shift;; esac; done

remote_env=$(printf 'NAME=vllm_node IMAGE=qwen38-flash-dgx HF_CACHE=/home/david/models/hfcache PORT=%q SEQS=%q GPU_MEM=%q MTP=%q CTX=%q PREWARM=1 EXTRA=%q' \
  "$PEER:$PEER_PORT" "${MAX_SEQS:-16}" "${GPU_UTIL:-0.80}" "${MTP:-2}" "${MAX_LEN:-262144}" "${EXTRA_ARGS[*]}")
"${SSH[@]}" "cd ~/src/qwen3.8-Flash-DGX && $remote_env scripts/serve.sh" || exit 1

socat TCP-LISTEN:"$PORT_HOST",fork,reuseaddr TCP:"$PEER:$PEER_PORT" &
relay=$!
trap 'kill $relay 2>/dev/null; "${SSH[@]}" "docker rm -f vllm_node" >/dev/null 2>&1' TERM INT EXIT
"${SSH[@]}" "docker logs -f vllm_node" &
"${SSH[@]}" "docker wait vllm_node"
