#!/usr/bin/env bash
set -Eeuo pipefail

if (( $# < 2 )); then
  echo "Verwendung: $0 <Ausgabeordner> <lokales Docker-Image> ..." >&2
  exit 2
fi
command -v docker >/dev/null
command -v syft >/dev/null

output=$1
shift
mkdir -p -- "$output"
for image in "$@"; do
  image_id=$(docker image inspect --format '{{.Id}}' "$image")
  digest=${image_id#sha256:}
  [[ "$digest" =~ ^[a-f0-9]{64}$ ]] || { echo "Ungültige Image-ID für $image" >&2; exit 1; }
  printf '%s\t%s\n' "$image" "$image_id"
  syft scan "docker:$image_id" -o "spdx-json=$output/$digest.spdx.json"
done
