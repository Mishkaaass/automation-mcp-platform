# Official Redis 8.2.13 / Alpine 3.22 linux/amd64 base.
# Rebuild with the signed Alpine security updates for the exact affected packages.
FROM docker.io/amd64/redis@sha256:4bb14c07ce857ce857405c3403df345b53639b25473bb57fc909d396f10eebb9
USER 0:0
RUN apk add --no-cache --upgrade \
    busybox=1.37.0-r24 \
    busybox-binsh=1.37.0-r24 \
    ssl_client=1.37.0-r24
USER 999:1000
