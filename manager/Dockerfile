FROM --platform=$BUILDPLATFORM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89 AS crypto-build
ARG SOURCE_DATE_EPOCH=1795824000
ARG BUILDARCH
ARG TARGETARCH
COPY crypto-tools.lock install_crypto_tools.py /inputs/
COPY crypto-modules/ /inputs/modules/
RUN SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH python3 /inputs/install_crypto_tools.py /inputs/crypto-tools.lock "$BUILDARCH" "$TARGETARCH" /out

FROM scratch AS crypto-artifacts
COPY --from=crypto-build /out/ /

FROM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
ARG SOURCE_DATE_EPOCH=1795824000
ARG TARGETARCH
# Alpine 3.24 security updates, using signed APKs and known hashes for each target.
RUN --mount=type=bind,source=alpine-security.lock,target=/tmp/alpine-security.lock \
    set -eu; \
    case "$TARGETARCH" in \
      amd64) arch=x86_64 ;; \
      arm64) arch=aarch64 ;; \
      *) exit 2 ;; \
    esac; \
    directory=$(mktemp -d); \
    while read -r package amd64_hash arm64_hash; do \
      digest=$amd64_hash; \
      if [ "$arch" = aarch64 ]; then digest=$arm64_hash; fi; \
      wget -q -O "$directory/$package" "https://dl-cdn.alpinelinux.org/alpine/v3.24/main/$arch/$package"; \
      printf '%s  %s\n' "$digest" "$directory/$package" | sha256sum -c -; \
    done < /tmp/alpine-security.lock; \
    apk add --no-network --no-cache "$directory"/*.apk; \
    rm -rf "$directory"; \
    rm -f /var/log/apk.log
WORKDIR /app
COPY --from=crypto-build /out/bin/ /usr/local/bin/
COPY --from=crypto-build /out/licenses/ /usr/share/licenses/factory-crypto/
COPY --from=crypto-build /out/build-inputs/ /usr/share/factory-crypto/build-inputs/
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY --chmod=0644 server.py smoke.py codex-seccomp.json claude_usage.py codex_usage.py registry_credentials.py registry_cli.py ./
COPY --chmod=0644 licenses/ /usr/share/licenses/factory-crypto/
LABEL factory.release.worker-images-contract="1"
EXPOSE 8080
CMD ["python3", "/app/server.py"]
