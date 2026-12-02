ARG N8N_IMAGE=n8nio/n8n:2.50.3@sha256:6dc48a8dbdfe070b3babacd128995635e61cd19da9172b9aa0d5546792bd4a23
FROM node:22-trixie-slim@sha256:f0960f8dc047f358e3fb428f36ccba21732194fa5f0cac849f401e63e62fb9e6 AS npm-security
ARG SOURCE_DATE_EPOCH=1795824000
WORKDIR /opt/factory-security
COPY --chmod=0644 security/n8n/dependencies/package*.json ./
RUN npm ci --ignore-scripts --omit=dev --no-audit --no-fund

FROM python:3.12-alpine@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89 AS apk-tools

FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf AS graphicsmagick-build
ARG SOURCE_DATE_EPOCH=1795824000
ARG TARGETARCH
COPY --chmod=0644 security/n8n/GraphicsMagick-1.3.49.tar.xz /tmp/graphicsmagick.tar.xz
RUN --mount=type=bind,source=security/n8n/graphicsmagick-build.lock,target=/tmp/graphicsmagick-build.lock \
    --mount=type=bind,source=security/n8n/build-graphicsmagick.sh,target=/tmp/build-graphicsmagick.sh \
    sh /tmp/build-graphicsmagick.sh "$TARGETARCH"

FROM ${N8N_IMAGE}
ARG SOURCE_DATE_EPOCH=1795824000
ARG TARGETARCH
USER root
RUN --mount=type=bind,source=security/n8n/alpine-security.lock,target=/tmp/alpine-security.lock \
    --mount=type=bind,source=security/apply-alpine.sh,target=/tmp/apply-alpine.sh \
    --mount=type=bind,from=apk-tools,source=/sbin/apk,target=/tmp/apk \
    --mount=type=bind,from=apk-tools,source=/usr/lib/libapk.so.3.0.0,target=/tmp/libapk.so.3.0.0 \
    LD_LIBRARY_PATH=/tmp FACTORY_APK_BIN=/tmp/apk sh /tmp/apply-alpine.sh "$TARGETARCH"
COPY --from=graphicsmagick-build /graphicsmagick.apk /tmp/graphicsmagick.apk
RUN --mount=type=bind,from=apk-tools,source=/sbin/apk,target=/tmp/apk \
    --mount=type=bind,from=apk-tools,source=/usr/lib/libapk.so.3.0.0,target=/tmp/libapk.so.3.0.0 \
    LD_LIBRARY_PATH=/tmp /tmp/apk add --no-network --allow-untrusted /tmp/graphicsmagick.apk \
    && rm /tmp/graphicsmagick.apk /var/log/apk.log \
    && gm version
ADD --checksum=sha256:fa0711dd513fa1386bbad3962a292cb813461cb57dedf07d6eb7efe76dffe897 \
    https://registry.npmjs.org/npm/-/npm-12.2.3.tgz /tmp/npm.tgz
RUN rm -rf /usr/local/lib/node_modules/npm \
    && mkdir /usr/local/lib/node_modules/npm \
    && tar -xzf /tmp/npm.tgz -C /usr/local/lib/node_modules/npm --strip-components=1 \
    && rm /tmp/npm.tgz
COPY --chmod=0644 worker/security/npm-tar/ /opt/factory-security/npm-tar/
COPY --chmod=0644 security/n8n/fix-npm-tar.mjs /opt/factory-security/fix-npm-tar.mjs
RUN chmod 0755 /opt/factory-security /opt/factory-security/npm-tar \
    && node /opt/factory-security/fix-npm-tar.mjs \
    && node /opt/factory-security/npm-tar/test.cjs
COPY --from=npm-security /opt/factory-security/node_modules /opt/factory-security/node_modules
COPY --chmod=0644 security/n8n/apply-patches.mjs security/n8n/verify-patches.mjs /opt/factory-security/
RUN --network=none node /opt/factory-security/apply-patches.mjs \
    && node /opt/factory-security/verify-patches.mjs \
    && rm -rf /tmp/node-compile-cache
USER node
