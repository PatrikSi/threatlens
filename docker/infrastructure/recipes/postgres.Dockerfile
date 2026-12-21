FROM --platform=$BUILDPLATFORM docker.io/library/golang:1.27.5-trixie@sha256:9e90ede802d84ae4c908cea5ebd9751386bd5c925d94e51c45b38844341e4e50 AS gosu-build
ARG TARGETARCH
ENV GOTOOLCHAIN=local CGO_ENABLED=0 GOPROXY=https://proxy.golang.org GOSUMDB=sum.golang.org
WORKDIR /src/gosu
ADD --checksum=sha256:2b70da8a5480fafedc16bb1fc91b572f064d03df736cbd91a616af2f1b66ab51 https://codeload.github.com/tianon/gosu/tar.gz/29b939aa5bd4dc588af765b8248f6e39150d2565 /tmp/gosu-source.tar.gz
RUN test "$(go version | awk '{print $3}')" = go1.27.5 \
    && case "$TARGETARCH" in amd64|arm64) ;; *) exit 1 ;; esac \
    && tar -xzf /tmp/gosu-source.tar.gz --strip-components=1 \
    && go mod download && go mod verify \
    && mkdir -p /out/licenses/gosu /out/licenses/go /out/licenses/moby-sys-user /out/licenses/x-sys \
    && cp LICENSE /out/licenses/gosu/ \
    && cp /usr/local/go/LICENSE /usr/local/go/PATENTS /out/licenses/go/ \
    && cp /go/pkg/mod/github.com/moby/sys/user@v0.4.1/LICENSE /out/licenses/moby-sys-user/ \
    && cp /go/pkg/mod/golang.org/x/sys@v0.1.0/LICENSE /go/pkg/mod/golang.org/x/sys@v0.1.0/PATENTS /out/licenses/x-sys/ \
    && GOOS=linux GOARCH="$TARGETARCH" go build -mod=readonly -trimpath '-ldflags=-d -w' -buildvcs=false -o /out/gosu . \
    && go version -m /out/gosu > /out/gosu-buildinfo.txt \
    && go mod vendor \
    && tar -czf /out/gosu-vendor.tar.gz vendor go.mod go.sum \
    && cp /tmp/gosu-source.tar.gz /out/

FROM docker.io/library/postgres:16.16-trixie@sha256:ecbbbb0453093dc78b6b392958709fe7a7c631c1e860f0123ef4938c2c5246ea
COPY --from=gosu-build --chmod=0755 /out/gosu /usr/local/bin/gosu
COPY --from=gosu-build /out/licenses/ /usr/share/doc/threatlens-infrastructure/licenses/
COPY --from=gosu-build /out/gosu-source.tar.gz /out/gosu-vendor.tar.gz /usr/share/doc/threatlens-infrastructure/sources/
COPY --from=gosu-build /out/gosu-buildinfo.txt /usr/share/doc/threatlens-infrastructure/
COPY sources.lock.json README.md MODIFICATIONS.txt LICENSE.threatlens.txt /usr/share/doc/threatlens-infrastructure/
COPY recipes/ /usr/share/doc/threatlens-infrastructure/build/recipes/
COPY upstream/ /usr/share/doc/threatlens-infrastructure/upstream/
COPY generate-metadata.sh /usr/share/doc/threatlens-infrastructure/build/
COPY verify-postgres-source-coverage.sh /usr/share/doc/threatlens-infrastructure/build/
COPY postgres-source-coverage.json postgres-source-coverage.tsv /usr/share/doc/threatlens-infrastructure/
ARG BUILD_DATE=unknown
ARG APP_VERSION=2.3.0
ARG VCS_REF=unknown
ENV APP_VERSION=${APP_VERSION}
RUN BUILD_DATE="$BUILD_DATE" VCS_REF="$VCS_REF" sh /usr/share/doc/threatlens-infrastructure/build/generate-metadata.sh postgres \
    && postgres --version | grep -F '16.16' \
    && gosu --version | grep -E '^1\.20 '
LABEL org.opencontainers.image.title="ThreatLens PostgreSQL" \
      org.opencontainers.image.description="PostgreSQL 16.16 with unchanged gosu 1.20 rebuilt on patched Go" \
      org.opencontainers.image.vendor="ThreatLens contributors" \
      org.opencontainers.image.source="https://github.com/PatrikSi/threatlens" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.licenses="PostgreSQL AND Apache-2.0 AND BSD-3-Clause" \
      io.threatlens.source-materials="https://github.com/PatrikSi/threatlens/releases/download/sources-postgres-16.16-9385cb218b40/postgres-16.16-apt-sources.zip" \
      io.threatlens.component="postgres"
