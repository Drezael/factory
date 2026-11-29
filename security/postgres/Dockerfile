ARG POSTGRES_IMAGE=postgres:17.12-alpine3.24@sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73
FROM golang:1.27.4-alpine3.24@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS gosu-build
ARG SOURCE_DATE_EPOCH=1795824000
COPY security/postgres/gosu-source.lock /tmp/gosu-source.lock
RUN set -eu; read -r digest url < /tmp/gosu-source.lock; \
    wget -q -O /tmp/gosu.tar.gz "$url"; \
    printf '%s  /tmp/gosu.tar.gz\n' "$digest" | sha256sum -c -; \
    mkdir /src; tar -xzf /tmp/gosu.tar.gz -C /src --strip-components=1
WORKDIR /src
RUN go mod download && go mod verify
RUN --network=none CGO_ENABLED=0 go build -mod=readonly -trimpath -buildvcs=false \
    -ldflags='-s -w -buildid= -X main.Version=1.20' -o /out/gosu .

FROM ${POSTGRES_IMAGE}
ARG SOURCE_DATE_EPOCH=1795824000
ARG TARGETARCH
RUN --mount=type=bind,source=security/alpine-security.lock,target=/tmp/alpine-security.lock \
    --mount=type=bind,source=security/apply-alpine.sh,target=/tmp/apply-alpine.sh \
    sh /tmp/apply-alpine.sh "$TARGETARCH"
COPY --from=gosu-build --chmod=0755 /out/gosu /usr/local/bin/gosu
