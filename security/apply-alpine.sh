#!/bin/sh
set -eu
case "$1" in amd64) arch=x86_64 ;; arm64) arch=aarch64 ;; *) exit 2 ;; esac
directory=$(mktemp -d)
trap 'rm -rf "$directory"' EXIT
while read -r package amd64_hash arm64_hash; do
    digest=$amd64_hash
    if [ "$arch" = aarch64 ]; then digest=$arm64_hash; fi
    wget -q -O "$directory/$package" "https://dl-cdn.alpinelinux.org/alpine/v3.24/main/$arch/$package"
    printf '%s  %s\n' "$digest" "$directory/$package" | sha256sum -c -
done < /tmp/alpine-security.lock
"${FACTORY_APK_BIN:-apk}" add --no-network --no-cache "$directory"/*.apk
rm -f /var/log/apk.log
