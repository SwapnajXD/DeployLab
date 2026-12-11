#!/usr/bin/env bash
set -euo pipefail

image=$1
container=''
cleanup() {
    if [[ -n "$container" ]]; then
        docker logs "$container" >&2 || true
        docker rm -f "$container" >/dev/null || true
    fi
}
trap cleanup EXIT

for port in 80 3000; do
    flags=()
    if [[ "$port" == 3000 ]]; then
        flags+=(--read-only --env PORT=3000)
    fi
    container=$(docker run -d --pull=never --cap-drop=ALL --security-opt=no-new-privileges \
        --publish "127.0.0.1::${port}" "${flags[@]}" "$image")
    url="http://$(docker port "$container" "$port/tcp")"
    curl -fsS --retry 10 --retry-all-errors --retry-delay 1 --max-time 3 "$url/readyz" | jq -e '.status == "ready"'
    curl -fsS --max-time 3 "$url/" | jq -e '.status == "ready"'
    curl -fsS --max-time 3 -H 'Accept: text/html' "$url/" | grep 'data-experiments="disabled"' >/dev/null
    curl -fsS --max-time 3 "$url/healthz" | jq -e '.status == "ok"'
    curl -fsS --max-time 3 "$url/api/runtime" | jq -e '.hostname and .requestId and (.uptimeSeconds >= 0)'
    curl -fsS --max-time 3 "$url/version" | jq -e \
        --arg version "$RELEASE_VERSION" --arg sha "$GITHUB_SHA" --arg time "$BUILD_TIME" \
        '.version == $version and .gitSha == $sha and .buildTime == $time'
    curl -fsS --max-time 3 "$url/metrics" | grep 'http_requests_total' >/dev/null
    for endpoint in cpu logs; do
        test "$(curl -sS --max-time 3 -o /dev/null -w '%{http_code}' -X POST "$url/api/experiments/$endpoint")" = 404
    done
    test "$(docker exec "$container" id -u)" = 10001
    test "$(docker exec "$container" id -g)" = 10001
    docker stop --time 15 "$container" >/dev/null
    test "$(docker inspect --format '{{.State.ExitCode}}' "$container")" = 0
    docker logs "$container" | jq -es 'any(.[]; .event == "server_signal" and (.message | endswith("term"))) and any(.[]; .event == "server_stopped")'
    docker rm "$container" >/dev/null
    container=''
done
