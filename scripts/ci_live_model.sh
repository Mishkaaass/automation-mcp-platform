#!/usr/bin/env bash
# Disposable hosted CPU inference. No paid API keys, cloud inference or curl|sh.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "${GITHUB_REPOSITORY:-}" = Mishkaaass/automation-mcp-platform
python_bin="$1"
evidence="$2"
root="$(mktemp -d "$RUNNER_TEMP/flowops-model.XXXXXXXX")"
archive="$root/ollama.tar.zst"
curl --fail --location --proto '=https' --retry 3 --max-time 360 \
  https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-linux-amd64.tar.zst \
  --output "$archive"
printf '%s  %s\n' af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d "$archive" | sha256sum -c -
mkdir "$root/runtime" "$root/models"
tar --zstd -xf "$archive" -C "$root/runtime"
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_MODELS="$root/models"
export OLLAMA_NO_CLOUD=1
export OLLAMA_NUM_PARALLEL=2
export OLLAMA_MAX_LOADED_MODELS=1
export OLLAMA_CONTEXT_LENGTH=2048
export OLLAMA_KEEP_ALIVE=10m
export OLLAMA_DEBUG=false
"$root/runtime/bin/ollama" serve > "$root/ollama.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
for i in $(seq 1 60); do
    if curl --silent --fail --max-time 2 http://127.0.0.1:11434/api/version >/dev/null; then break; fi
    kill -0 "$pid"
    sleep 1
done
curl --fail --silent http://127.0.0.1:11434/api/version > "$evidence/ollama-version.json"
timeout 360 "$root/runtime/bin/ollama" pull qwen2.5:1.5b
"$python_bin" -m scripts.verify_live_model --model qwen2.5:1.5b --digest-prefix 65ec06548149 \
  --report "$evidence/live-model-acceptance.json"
