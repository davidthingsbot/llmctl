#!/usr/bin/env bash
# KIND=image-gen: registry, OpenAI endpoint, LAN default, prereqs, generated launcher with EXTRA_ARGS/ENV_EXTRA.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/home/.config/llmctl/services.d" "$TMP/home/bin" "$TMP/weights"
printf 'MACHINE_NAME=trial\nACCEL=cpu\nENABLE_BUILTIN_MODELS=0\nHERMES_ENABLE=0\nOPENCLAW_ENABLE=0\n' > "$TMP/home/.config/llmctl/machine.conf"
printf '#!/bin/sh\nexit 0\n' > "$TMP/home/bin/python"; chmod +x "$TMP/home/bin/python"
cat > "$TMP/home/.config/llmctl/services.d/imagegen.conf" <<EOF
KIND=image-gen
PORT=19480
PYTHON=$TMP/home/bin/python
SERVICE_SCRIPT=$ROOT/imagegen_service.py
MODEL_REF=$TMP/models.json
EXTRA_ARGS="--out-dir $TMP/out"
ENV_EXTRA="HF_HUB_OFFLINE=1"
EOF
python3 - "$ROOT/llmctl" "$TMP/harness.sh" <<'PY'
import pathlib, sys
src = pathlib.Path(sys.argv[1]).read_text()
marker = 'case "${1:-menu}" in\n'
assert marker in src
pathlib.Path(sys.argv[2]).write_text(src.split(marker, 1)[0] + '''
[[ "${S_KIND[imagegen]:-}" == image-gen ]] || exit 21
[[ "${S_HOST[imagegen]}" == 0.0.0.0 && "${S_LEND[imagegen]}" == 0 && "${S_HEALTH[imagegen]}" == /health ]] || exit 22
[[ "$(svc_path imagegen)" == /v1/images/generations ]] || exit 23
case "${1:-}" in
  noweights) (svc_check_prereqs imagegen) 2>/dev/null && exit 24; exit 0;;
esac
svc_check_prereqs imagegen
write_service_run_script imagegen
''')
PY
printf '{"default":"m","models":{"m":{"path":"%s"}}}\n' "$TMP/weights" > "$TMP/models.json"
HOME="$TMP/home" bash "$TMP/harness.sh" noweights   # default model not downloaded: prereqs must refuse
printf '{}\n' > "$TMP/weights/model_index.json"
HOME="$TMP/home" bash "$TMP/harness.sh"
run="$TMP/home/.config/llmctl/run-svc-imagegen.sh"
bash -n "$run"
grep -q "^export HF_HUB_OFFLINE=1$" "$run"
grep -q -- "imagegen_service.py\" --host 0.0.0.0 --port 19480 \\\\$" "$run"
grep -q -- "--models-file \"$TMP/models.json\" --out-dir $TMP/out$" "$run"
printf 'PASS: image-gen service kind — registry, OpenAI endpoint, prereqs, launcher\n'
