# syntax=docker/dockerfile:1.29.0@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# CI may supply a checkout-scoped local alias ONLY after verifying the same
# pinned upstream digest. Local builds default to the official digest.
ARG N8N_BASE=docker.n8n.io/n8nio/n8n:3.7.6@sha256:159f0a34add1ebc16dfc788997f2c2d7efafc505527ce735564245520df7d7b4
FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e AS apktools
RUN apk add --no-cache apk-tools-static=3.0.15-r0
FROM ${N8N_BASE}
USER root
RUN --mount=from=apktools,source=/sbin/apk.static,target=/tmp/apk.static,ro --mount=from=apktools,source=/etc/apk/keys,target=/tmp/apk-keys,ro set -eux; printf '%s\n' 'https://dl-cdn.alpinelinux.org/alpine/v3.25/main' 'https://dl-cdn.alpinelinux.org/alpine/v3.25/community' > /tmp/flowops-repositories; /tmp/apk.static --keys-dir /tmp/apk-keys --repositories-file /tmp/flowops-repositories add --no-cache busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 alpine-release=3.25.1-r0 ssl_client=1.38.0-r13; rm /tmp/flowops-repositories; test ! -e /sbin/apk
COPY patch-n8n.cjs /tmp/patch-n8n.cjs
COPY domutils-package-lock.json parse5-package-lock.json /usr/local/share/flowops-patches/
RUN set -eux; command -v npm; for pkg in domutils parse5; do case "$pkg" in domutils) version=4.1.2;; parse5) version=8.1.1;; esac; dir="/tmp/flowops-npm/$pkg"; mkdir -p "$dir"; printf '{"name":"%s","private":true,"dependencies":{"%s":"%s"}}\n' "$pkg" "$pkg" "$version" > "$dir/package.json"; cp "/usr/local/share/flowops-patches/$pkg-package-lock.json" "$dir/package-lock.json"; npm --prefix "$dir" ci --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org; done; node /tmp/patch-n8n.cjs; rm -rf /tmp/flowops-npm /tmp/patch-n8n.cjs; npm cache clean --force
LABEL org.opencontainers.image.title="FlowOps n8n lab derivative" org.opencontainers.image.base.name="docker.n8n.io/n8nio/n8n:3.7.6" org.opencontainers.image.base.digest="sha256:159f0a34add1ebc16dfc788997f2c2d7efafc505527ce735564245520df7d7b4"
USER node
