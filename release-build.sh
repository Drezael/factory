#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

# Fixed for this release. Advance with the Debian snapshot and package locks.
epoch=1795824000
platform=${1:-linux/amd64}
case "$platform" in linux/amd64|linux/arm64) ;; *) echo "Unsupported platform: $platform" >&2; exit 2 ;; esac
options=(--platform "$platform" --build-arg "SOURCE_DATE_EPOCH=$epoch"
         --provenance=false --output type=docker,rewrite-timestamp=true)
for provider in codex claude gemini; do
  docker buildx build "${options[@]}" -t "factory-audit-$provider:locked" -f "worker/Dockerfile.$provider" .
done
docker buildx build "${options[@]}" -t factory-audit-registry:locked ./github-registry
docker buildx build "${options[@]}" -t factory-audit-manager:locked ./manager
