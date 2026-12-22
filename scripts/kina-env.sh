#!/bin/bash
# Print the .env lines Kina needs to use this machine's running model and speech services.
# THE OUTPUT CONTAINS THE API KEY. Changes nothing; notes go to stderr, settings to stdout.
#
#   kina-env.sh                       the running model, for a Kina on another machine (this host's name)
#   kina-env.sh --local               for a Kina on this machine (127.0.0.1)
#   kina-env.sh --host 100.64.0.1     any other name or address for this machine
#   kina-env.sh [options] <model>     a given llmctl model, running or not
set -euo pipefail
LLMCTL="$(dirname "$(readlink -f "$0")")/../llmctl"
CONF="$HOME/.config/llmctl"
HOST=$(hostname -s); MODEL=""

die()  { echo "kina-env: $*" >&2; exit 1; }
note() { echo "kina-env: $*" >&2; }
while (($#)); do case "$1" in
  --local) HOST=127.0.0.1; shift;;
  --host) [[ -n ${2:-} ]] || die "--host needs a value"; HOST=$2; shift 2;;
  -h|--help) sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 0;;
  -*) die "unknown option: $1";;
  *) [[ -z $MODEL ]] || die "give one model"; MODEL=$1; shift;;
esac; done

conf_get() { sed -n "s/^$2=//p" "$1" | head -n1 | tr -d "\"'"; }
answers()  { curl -s -o /dev/null -m 3 "http://127.0.0.1:$1/"; }   # any HTTP reply counts, 401 and 404 included

if [[ -z $MODEL ]]; then
  running=()
  for f in "$CONF"/models.d/*.conf; do
    port=$(conf_get "$f" PORT)
    if [[ -n $port ]] && answers "$port"; then running+=("$(basename "$f" .conf)"); fi
  done
  ((${#running[@]})) || die "no model is running; start one with llmctl, or name one"
  ((${#running[@]} == 1)) || die "several models are running, name one: ${running[*]}"
  MODEL=${running[0]}
fi
[[ -f $CONF/models.d/$MODEL.conf ]] || die "no such model: $MODEL"

# llmctl resolves the key, the port and the served name.
settings=$("$LLMCTL" env "$MODEL")
field() { sed -n "s/^export $1=//p" <<<"$settings"; }
URL=$(field OPENAI_BASE_URL); KEY=$(field OPENAI_API_KEY); ID=$(field OPENAI_MODEL)
[[ -n $URL && -n $KEY && -n $ID ]] || die "llmctl env $MODEL did not give a URL, key and model name"

# The key goes to curl through a file descriptor, so it never shows in the process list.
if served=$(curl -fs -m 10 -H @<(printf 'Authorization: Bearer %s\n' "$KEY") "$URL/models"); then
  grep -qF "\"$ID\"" <<<"$served" || note "warning: the server does not list the name $ID"
else
  note "warning: $MODEL did not accept a request with this key (is it running?)"
fi

PORT=${URL##*:}; PORT=${PORT%%/*}
BASE="http://$HOST:$PORT"
case "$(conf_get "$CONF/models.d/$MODEL.conf" BACKEND)" in
  llamacpp) SEED=SEED_LLAMACPP; DEFAULT=LLAMA_CPP_DEFAULT_BASE_URL;;
  *)        SEED=SEED_VLLM;     DEFAULT=VLLM_DEFAULT_BASE_URL;;
esac

cat <<OUT
# LLM: $MODEL. Both URLs are without /v1 and must match.
$DEFAULT=$BASE
${SEED}_BASE_URL=$BASE
${SEED}_MODEL=$ID
${SEED}_API_KEY=$KEY
OUT

speech() {  # <service> <variable>
  local f="$CONF/services.d/$1.conf" port
  [[ -f $f ]] || return 0
  port=$(conf_get "$f" PORT)
  if answers "$port"; then echo "$2=http://$HOST:$port/v1"; else note "$1 is not running, left out"; fi
}
echo
echo "# Speech: with /v1, no key."
speech whisper SEED_SPEECH_INPUT_BASE_URL
speech kokoro SEED_SPEECH_OUTPUT_BASE_URL
