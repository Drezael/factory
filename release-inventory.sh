#!/usr/bin/env bash
set -Eeuo pipefail

scope_options=(--scope full)
if [[ ${1:-} == --partial ]]; then
  scope_options=(--scope partial)
  shift
  while [[ $# -gt 0 && $1 != -- ]]; do
    scope_options+=(--component "$1")
    shift
  done
  [[ ${1:-} == -- ]] || { echo 'Teilprüfung: --partial NAME=IMAGE ... -- AUSGABE IMAGE ...' >&2; exit 2; }
  shift
fi
if (( $# < 2 )); then
  echo "Verwendung: $0 <Ausgabeordner> <lokales Docker-Image> ..." >&2
  exit 2
fi
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
syft='anchore/syft:v1.57.1@sha256:03215d0e98b661d0ecbc8575dbc14d65be1743b5de5df6410aecb7e80f95b060'
# Use the pinned scanner binaries without sharing the host's Docker socket.
grype='anchore/grype:v0.122.1@sha256:661583704a253c0448ed63998b5ea2cd9d5a76ee71eedc4aed439b8ce3e93a1c'
output=$1
shift
[[ ! -e "$output/images.tsv" ]] || { echo 'Neuen Ausgabeordner verwenden; historische Inventare bleiben erhalten.' >&2; exit 2; }
mkdir -p -- "$output"
scratch=$(mktemp -d)
container_id=
scanner_user="$(id -u):$(id -g)"
cleanup() {
  if [[ -n "$container_id" ]]; then docker rm -v "$container_id" >/dev/null || true; fi
  find "$scratch" -depth -delete
}
trap cleanup EXIT
database=${FACTORY_RELEASE_GRYPE_DB:-$scratch/db}
mkdir -p -- "$database" "$scratch/work"
database=$(cd -- "$database" && pwd)
docker run --rm --user "$scanner_user" -v "$database:/database" -v "$scratch/work:/work" \
  -e TMPDIR=/work -e GRYPE_DB_CACHE_DIR=/database -e GRYPE_CHECK_FOR_APP_UPDATE=false "$grype" db update >&2
printf 'image\timage_id\tplatform\n' > "$scratch/images.tsv"
for image in "$@"; do
  image_id=$(docker image inspect --format '{{.Id}}' "$image")
  platform=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")
  digest=${image_id#sha256:}
  [[ "$digest" =~ ^[a-f0-9]{64}$ ]] || { echo "Ungültige Image-ID für $image" >&2; exit 1; }
  printf 'Inventar: %s (%s)\n' "$image" "$image_id" >&2
  docker image save -o "$scratch/image.tar" "$image_id"
  python3 "$script_dir/release-image-identity.py" "$scratch/image.tar" "$image_id" "$platform" "$scratch/identity.json"
  docker run --rm --network none --user "$scanner_user" -e SYFT_CHECK_FOR_APP_UPDATE=false \
    -v "$scratch:/inputs:ro" -v "$scratch/work:/work" -e TMPDIR=/work "$syft" scan docker-archive:/inputs/image.tar --source-name "$image_id" \
    -o spdx-json > "$scratch/sbom.json"
  docker run --rm --network none --user "$scanner_user" -v "$scratch:/inputs:ro" -v "$database:/database:ro" \
    -v "$scratch/work:/work" -e TMPDIR=/work -e GRYPE_DB_CACHE_DIR=/database -e GRYPE_DB_AUTO_UPDATE=false -e GRYPE_CHECK_FOR_APP_UPDATE=false \
    "$grype" sbom:/inputs/sbom.json -o json > "$scratch/vulnerabilities.json"
  container_id=$(docker create --network none --entrypoint /bin/true "$image_id")
  docker export "$container_id" | python3 "$script_dir/release-notices.py" > "$scratch/notices.json"
  docker rm -v "$container_id" >/dev/null
  container_id=
  gzip -n -9 -c "$scratch/sbom.json" > "$output/$digest.spdx.json.gz"
  gzip -n -9 -c "$scratch/vulnerabilities.json" > "$output/$digest.vulnerabilities.json.gz"
  gzip -n -9 -c "$scratch/notices.json" > "$output/$digest.notices.json.gz"
  cp -- "$scratch/identity.json" "$output/$digest.identity.json"
  printf '%s\t%s\t%s\n' "$image" "$image_id" "$platform" >> "$scratch/images.tsv"
done
mv -- "$scratch/images.tsv" "$output/images.tsv"

python3 "$script_dir/release_inventory_contract.py" "$output" "${scope_options[@]}" >&2
