#!/usr/bin/env bash
# Disposable GitHub-hosted acceptance only; never attach to an existing Redis.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "${GITHUB_REPOSITORY:-}" = Mishkaaass/automation-mcp-platform
python_bin="$1"
evidence="$2"
base='docker.io/amd64/redis@sha256:4bb14c07ce857ce857405c3403df345b53639b25473bb57fc909d396f10eebb9'
image='flowops-redis-acceptance:patched'
docker pull --platform linux/amd64 "$base"
docker image inspect "$base" --format '{{.Id}}' > "$evidence/redis-base-image-id.txt"
docker build --platform linux/amd64 --pull --no-cache --tag "$image" deploy/redis
docker image inspect "$image" --format '{{.Id}}' > "$evidence/redis-image-id.txt"
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
    --entrypoint apk "$image" info -v > "$evidence/redis-packages.txt"
for pkg in busybox busybox-binsh ssl_client; do
    grep -Fx "$pkg-1.37.0-r24" "$evidence/redis-packages.txt"
done
trivy image --image-src docker --scanners vuln --format json --output "$evidence/redis-vulnerabilities.json" "$image"
trivy image --image-src docker --scanners vuln --severity CRITICAL --exit-code 1 "$image"
trivy image --image-src docker --scanners vuln --severity HIGH --ignore-unfixed --exit-code 1 "$image"
trivy image --image-src docker --format cyclonedx --output "$evidence/redis-sbom.cdx.json" "$image"
export FLOWOPS_REDIS_PASSWORD
FLOWOPS_REDIS_PASSWORD="$("$python_bin" -c 'import secrets;print(secrets.token_hex(32))')"
cid="$(docker run --rm -d --platform linux/amd64 --read-only --tmpfs /data:rw,noexec,nosuid,size=16m \
    --cap-drop ALL --security-opt no-new-privileges --memory 160m --cpus 1 --user 999:1000 \
    -p 127.0.0.1:16379:6379 "$image" redis-server --bind 0.0.0.0 --protected-mode yes \
    --requirepass "$FLOWOPS_REDIS_PASSWORD" --save '' --appendonly no \
    --maxmemory 64mb --maxmemory-policy noeviction)"
trap 'docker stop "$cid" >/dev/null || true' EXIT
"$python_bin" - <<'PY'
import os,time
from flowops.support_distributed import redis_client
from redis.exceptions import RedisError
client=redis_client(os.environ["FLOWOPS_REDIS_PASSWORD"])
for i in range(30):
    try:
        if client.ping(): break
    except RedisError: time.sleep(.3)
else: raise RuntimeError("Owned Redis failed readiness")
client.close()
PY
"$python_bin" -m scripts.verify_distributed --report "$evidence/distributed-support.json"
