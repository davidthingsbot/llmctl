#!/bin/bash
# GLM-5.3-Flash EXL3 2.5bpw on dw-spark1 alone, driven from dw-spark0: MiaAI-Lab/GLM-5.3-Flash-1210-DGX-Spark (TensorFold,
# DFlash2, TP=1) run on the peer. Same shape as qwen4-35b-spark1.sh, and the two cannot run together: each needs dw-spark1.
#
# The container listens only on dw-spark1's fabric address (10.100.100.11:18303) and needs the API key. This script relays
# dw-spark0's --port to it with socat on all interfaces, so llmctl's health probe, Hermes (127.0.0.1) and open-webui (the
# LAN address) reach it like a local model.
#
# Peer prerequisites (prepared 2026-12-22): the checkout ~/work/glm53-1210-spark at ccfc2be with its image
# (tensorfold-glm53-spark:<patch hash>, built on dw-spark0), and ~/models/hf/GLM-5.3-Flash-{EXL3-2.5bpw,DFlash2}.
#
# Thinking is on at high effort by default, the setting of the 2026-12-09 battery; a request can override both.
# The recipe's own memory guard stops the server when dw-spark1 stays under 2.5 GiB available.
# The container is named vllm_node so llmctl's generated teardown removes it on the peer.
set -uo pipefail
PEER=10.100.100.11; PEER_PORT=18303
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=5 -o ServerAliveInterval=15 "$PEER")
PORT_HOST=19445; NAME=glm53-flash-spark1; KEY=""
while (($#)); do case "$1" in
  --port) PORT_HOST="$2"; shift 2;; --served-model-name) NAME="$2"; shift 2;; --api-key) KEY="$2"; shift 2;;
  *) echo "unknown argument: $1" >&2; exit 2;; esac; done
[ -n "$KEY" ] || { echo "--api-key is required" >&2; exit 2; }

# The key crosses on stdin, not on a command line.
printf '%s\n' "$KEY" | "${SSH[@]}" 'umask 077; mkdir -p ~/.cache/glm53-serve && cat > ~/.cache/glm53-serve/api-key' || exit 1
remote_env=$(printf 'TP=1 CONTAINER_NAME=vllm_node SERVED_NAME=%q HOST=%q PORT=%q CONTEXT=%q PARALLEL=%q THINKING=1 REASONING_EFFORT=high MODEL_SOURCE=local' \
  "$NAME" "$PEER" "$PEER_PORT" "${MAX_LEN:-auto}" "${MAX_SEQS:-4}")
trap '"${SSH[@]}" "docker rm -f vllm_node" >/dev/null 2>&1' EXIT
"${SSH[@]}" "docker rm -f vllm_node >/dev/null 2>&1; cd ~/work/glm53-1210-spark && export TENSORFOLD_API_KEY=\$(cat ~/.cache/glm53-serve/api-key) && MODEL_DIR=\$HOME/models/hf/GLM-5.3-Flash-EXL3-2.5bpw DFLASH2_DIR=\$HOME/models/hf/GLM-5.3-Flash-DFlash2 $remote_env ./start.sh" || exit 1

socat TCP-LISTEN:"$PORT_HOST",fork,reuseaddr TCP:"$PEER:$PEER_PORT" &
relay=$!
trap 'kill $relay 2>/dev/null; "${SSH[@]}" "docker rm -f vllm_node" >/dev/null 2>&1' TERM INT EXIT
"${SSH[@]}" "docker logs -f vllm_node" &
"${SSH[@]}" "docker wait vllm_node"
