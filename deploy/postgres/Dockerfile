# Build from the exact tested PostgreSQL upstream and install the real replacement.
FROM postgres:18.7-alpine3.25@sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5 AS patched
RUN set -eux; apk add --no-cache libapk=3.0.15-r0 apk-tools=3.0.15-r0 krb5-libs=1.22.5-r0 busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 ssl_client=1.38.0-r13 su-exec=0.3-r0; test -f /usr/local/bin/gosu; old="$(sha256sum /usr/local/bin/gosu | cut -d ' ' -f1)"; rm /usr/local/bin/gosu; cp /sbin/su-exec /usr/local/bin/gosu; chmod 0755 /usr/local/bin/gosu; cmp /usr/local/bin/gosu /sbin/su-exec; test "$old" != "$(sha256sum /usr/local/bin/gosu | cut -d ' ' -f1)"; test "$(gosu postgres id -u)" = "$(id -u postgres)"

# Only the corrected rootfs is distributed: old upstream executable layers
# are not part of the final image. Preserve the upstream runtime contract.
FROM scratch
COPY --from=patched / /
ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LANG=en_US.utf8 PG_MAJOR=18 PG_VERSION=18.7 \
    PG_SHA256=441dfae4280cae3e0425e5f876f80559fb0731c140f1aae22b3e5a54d0411bfd \
    PGDATA=/var/lib/postgresql/18/docker
LABEL org.opencontainers.image.title="FlowOps PostgreSQL lab derivative" org.opencontainers.image.base.name="postgres:18.7-alpine3.25" org.opencontainers.image.base.digest="sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5"
WORKDIR /
RUN set -eux; test ! -L /usr/local/bin/gosu; cmp /usr/local/bin/gosu /sbin/su-exec; test "$(gosu postgres id -u)" = "$(id -u postgres)"; postgres --version; test -x /usr/local/bin/docker-entrypoint.sh
VOLUME ["/var/lib/postgresql"]
ENTRYPOINT ["docker-entrypoint.sh"]
STOPSIGNAL SIGINT
EXPOSE 5432
CMD ["postgres"]
