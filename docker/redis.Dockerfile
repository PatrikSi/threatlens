FROM docker.io/library/redis:7.4.12-alpine3.22@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe
RUN sha256sum /usr/local/bin/redis-server /usr/local/bin/docker-entrypoint.sh > /tmp/upstream-runtime.sha256 \
    && awk '!/^#/ && NF && $0 !~ /\/v3\.22\/(main|community)$/ { exit 1 }' /etc/apk/repositories \
    && apk upgrade --no-cache \
    && sha256sum -c /tmp/upstream-runtime.sha256 \
    && rm -f /tmp/upstream-runtime.sha256
ADD --checksum=sha256:324ab63d55c607639b419f547b213c62ae39ff50e09870e450a11c272567b84f https://github.com/redis/redis/archive/refs/tags/7.4.12.tar.gz /usr/share/doc/threatlens-infrastructure/sources/redis-7.4.12-source.tar.gz
COPY sources.lock.json README.md MODIFICATIONS.txt LICENSE.threatlens.txt redis-license-paths.txt /usr/share/doc/threatlens-infrastructure/
COPY recipes/ /usr/share/doc/threatlens-infrastructure/build/recipes/
COPY upstream/ /usr/share/doc/threatlens-infrastructure/upstream/
COPY generate-metadata.sh /usr/share/doc/threatlens-infrastructure/build/
COPY --chmod=0755 start-redis.sh /usr/local/bin/threatlens-start-redis
COPY start-redis.sh /usr/share/doc/threatlens-infrastructure/build/
ARG BUILD_DATE=unknown
ARG APP_VERSION=2.3.0
ARG VCS_REF=unknown
ENV APP_VERSION=${APP_VERSION}
RUN BUILD_DATE="$BUILD_DATE" VCS_REF="$VCS_REF" sh /usr/share/doc/threatlens-infrastructure/build/generate-metadata.sh redis \
    && redis-server --version | grep -F 'v=7.4.12'
LABEL org.opencontainers.image.title="ThreatLens Redis" \
      org.opencontainers.image.description="Redis 7.4.12 with supported Alpine 3.22 package security updates" \
      org.opencontainers.image.vendor="ThreatLens contributors" \
      org.opencontainers.image.source="https://github.com/PatrikSi/threatlens" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.licenses="LicenseRef-Redis-RSALv2 OR SSPL-1.0" \
      io.threatlens.component="redis"
