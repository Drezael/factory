#!/usr/bin/env bash
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

# Fixed for this release. Advance with the Debian snapshot and package locks.
epoch=1795824000
platform=${1:-linux/amd64}
case "$platform" in linux/amd64|linux/arm64) ;; *) echo "Unsupported platform: $platform" >&2; exit 2 ;; esac
# A separate tag prefix is useful when producing a second publication from a clean tree.
prefix=${FACTORY_RELEASE_IMAGE_PREFIX:-factory-audit}
[[ "$prefix" =~ ^[a-z0-9][a-z0-9._-]*$ ]] || { echo "Ungültiger Release-Präfix: $prefix" >&2; exit 2; }
builder="factory-release-$(od -An -N 6 -tx1 /dev/urandom | tr -d ' \n')"
buildkit='moby/buildkit:v0.34.0@sha256:b059f8d7226d0b326bc871af489a5dddf65e36af4d20d14251b072974d9ee87c'
docker buildx create --name "$builder" --driver docker-container --driver-opt "image=$buildkit" >/dev/null
trap 'docker buildx rm "$builder" >/dev/null' EXIT

options=(--builder "$builder" --platform "$platform" --build-arg "SOURCE_DATE_EPOCH=$epoch"
         --provenance=false --output type=docker,rewrite-timestamp=true)
pids=()
build() {
  local name=$1 file=$2 context=$3
  docker buildx build "${options[@]}" -t "$prefix-$name:locked" -f "$file" "$context" &
  pids+=("$!")
}
for provider in codex claude gemini; do
  build "$provider" "worker/Dockerfile.$provider" .
done
build registry github-registry/Dockerfile ./github-registry
build manager manager/Dockerfile ./manager
build n8n security/n8n/Dockerfile .
build postgres security/postgres/Dockerfile .
failed=0
for pid in "${pids[@]}"; do
  wait "$pid" || failed=1
done
exit "$failed"
