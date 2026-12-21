FROM python:3.12.16-slim-trixie AS psycopg-build
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libc6-dev libpq-dev \
    && rm -rf /var/lib/apt/lists/*
COPY requirements-build.txt /build/requirements-build.txt
RUN python -m pip install --no-cache-dir --upgrade -r /build/requirements-build.txt
ADD --checksum=sha256:6fd29340a558cf80a918ce8f1cf6599777aa07d85a3b92aba155a03e2b36a2e6 https://codeload.github.com/psycopg/psycopg/tar.gz/e81d4474ef809f272d29ddc6b7cfabefc41091f2 /build/psycopg-3.3.10-source.tar.gz
RUN python -c "import tarfile; tarfile.open('/build/psycopg-3.3.10-source.tar.gz').extractall('/build/source', filter='data')" \
    && python -m pip wheel --no-cache-dir --no-index --no-deps --no-build-isolation \
      --wheel-dir /build/wheels /build/source/psycopg-e81d4474ef809f272d29ddc6b7cfabefc41091f2/psycopg_c \
    && { python --version; gcc --version; pg_config --version; } > /build/toolchain.txt \
    && python -m pip freeze --all > /build/build-tool-packages.txt \
    && sha256sum /build/wheels/*.whl > /build/wheel-sha256.txt \
    && tar -czf /build/psycopg-generated-c.tar.gz \
      -C /build/source/psycopg-e81d4474ef809f272d29ddc6b7cfabefc41091f2 \
      psycopg_c/psycopg_c/_psycopg.c psycopg_c/psycopg_c/pq.c
ADD --checksum=sha256:af1cb240a8133f105aa52684a3a3258339d7f2fd0bd4e2812698ff5cf5588c4e https://files.pythonhosted.org/packages/51/33/4cd27639502f010084bcef7a2036391dd637439901341ce1a530f36f6e51/certifi-2026.11.20.tar.gz /build/certifi-2026.11.20.tar.gz
ADD --checksum=sha256:1b3b6ff479a8c414bc3fa2c0852995695c4a026dcd6d0633b2dd092ca39c1cf7 https://files.pythonhosted.org/packages/f3/0d/f7b6ab21ec75897ed80c17d79b15951a719226b9fababf1e40ea74d69079/chardet-5.2.0.tar.gz /build/chardet-5.2.0.tar.gz

FROM python:3.12.16-slim-trixie AS runtime-base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PSYCOPG_IMPL=c

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends fonts-dejavu-core fonts-dejavu-extra libpcre2-8-0 perl-base libpq5 \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libpam0g)" ge '1.5.2-6+deb12u3' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libzstd1)" ge '1.5.4+dfsg2-5+deb12u1' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' zlib1g)" ge '1:1.2.13.dfsg-1+deb12u1' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libpcre2-8-0)" ge '10.42-1+deb12u2' \
    && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' perl-base)" ge '5.36.0-7+deb12u4' \
    && rm -rf /var/lib/apt/lists/*

FROM runtime-base AS runtime

WORKDIR /app

COPY requirements.txt requirements-lock.txt /app/
COPY --from=psycopg-build /build/wheels/ /tmp/psycopg-wheels/
COPY --from=psycopg-build /build/psycopg-3.3.10-source.tar.gz /usr/share/doc/threatlens/source/
COPY --from=psycopg-build /build/psycopg-generated-c.tar.gz /usr/share/doc/threatlens/source/
COPY --from=psycopg-build /build/certifi-2026.11.20.tar.gz /build/chardet-5.2.0.tar.gz /usr/share/doc/threatlens/source/
COPY --from=psycopg-build /build/toolchain.txt /build/wheel-sha256.txt /build/build-tool-packages.txt /usr/share/doc/threatlens/psycopg-build/
COPY requirements-build.txt /usr/share/doc/threatlens/psycopg-build/requirements-build.txt
RUN python -m pip install --no-cache-dir --upgrade pip==26.3.1 \
    && python -m pip install --no-cache-dir --no-index --no-deps /tmp/psycopg-wheels/psycopg_c-*.whl \
    && python -m pip install --no-cache-dir --only-binary=psycopg-c -r /app/requirements-lock.txt \
    && python -c "import psycopg.pq, importlib.util; assert psycopg.pq.__impl__ == 'c'; assert importlib.util.find_spec('psycopg_binary') is None" \
    && rm -rf /tmp/psycopg-wheels \
    && python -m pip uninstall --yes pip \
    && rm -rf /usr/local/lib/python3.12/ensurepip

COPY . /app
# Compile-only checks do not catch transport dependencies supplied by dev tools.
# Exercise the actual API, worker and Beat imports in the runtime-only image.
RUN python -c "import importlib.util, shutil; assert all(importlib.util.find_spec(name) is None for name in ('pip', 'ensurepip')); assert all(shutil.which(name) is None for name in ('pip', 'pip3', 'pip3.12'))"
RUN python -c "import app.main; import app.tasks.celery_app; import app.tasks.beat_scheduler; import app.tasks.bounded_beat"
RUN chmod +x /app/scripts/start-api.sh \
    && mkdir -p /usr/share/doc/threatlens \
    && mkdir -p /usr/share/doc/threatlens/licenses \
    && cp /app/compliance/LICENSE /usr/share/doc/threatlens/LICENSE \
    && cp /app/compliance/README.md /usr/share/doc/threatlens/README.md \
    && cp /app/compliance/licenses/*.txt /usr/share/doc/threatlens/licenses/ \
    && cp /app/compliance/psycopg-source.json /app/compliance/python-sources.json /app/compliance/psycopg-build.md /usr/share/doc/threatlens/psycopg-build/ \
    && cp /app/compliance/backend-apt-source-*.json /app/compliance/SOURCE-ACCESS.md /usr/share/doc/threatlens/ \
    && cp /app/compliance/psycopg/*.txt /usr/share/doc/threatlens/psycopg-build/ \
    && cp /app/compliance/recipes/backend.Dockerfile /usr/share/doc/threatlens/psycopg-build/backend.Dockerfile \
    && cp /app/scripts/verify_psycopg_runtime.py /usr/share/doc/threatlens/psycopg-build/verify_psycopg_runtime.py \
    && cp /app/requirements.txt /usr/share/doc/threatlens/backend-requirements.txt \
    && cp /app/requirements-lock.txt /usr/share/doc/threatlens/backend-requirements-lock.txt \
    && python /app/scripts/generate_dependency_inventory.py \
      --backend-output /usr/share/doc/threatlens/backend-runtime-dependencies.txt \
      --backend-metadata-output /usr/share/doc/threatlens/backend-runtime-package-metadata.json \
      --backend-legal-output-dir /usr/share/doc/threatlens/backend-runtime-package-legal \
      --backend-os-output /usr/share/doc/threatlens/backend-os-packages.txt \
      --backend-os-legal-output-dir /usr/share/doc/threatlens/backend-os-package-legal \
      --skip-frontend
RUN python /app/scripts/verify_psycopg_runtime.py --output /usr/share/doc/threatlens/psycopg-build/runtime-verification.json
RUN python /app/scripts/verify_python_source_materials.py --output /usr/share/doc/threatlens/psycopg-build/python-source-verification.json
RUN python /app/scripts/verify_backend_source_coverage.py --output /usr/share/doc/threatlens/backend-source-verification.json
RUN chmod -R a+rX /usr/share/doc/threatlens \
    && addgroup --system app && adduser --system --ingroup app app && chown -R app:app /app

ENV PYTHONPATH=/app
USER app
RUN python /app/scripts/verify_psycopg_runtime.py --output /tmp/threatlens-psycopg-final-check.json \
    && python /app/scripts/verify_python_source_materials.py --output /tmp/threatlens-python-source-final-check.json \
    && python /app/scripts/verify_backend_source_coverage.py --output /tmp/threatlens-backend-source-final-check.json \
    && rm /tmp/threatlens-psycopg-final-check.json /tmp/threatlens-python-source-final-check.json /tmp/threatlens-backend-source-final-check.json

ARG BUILD_DATE=unknown
ARG APP_VERSION=2.3.1
ARG VCS_REF=unknown
ENV APP_VERSION=${APP_VERSION}

LABEL org.opencontainers.image.title="ThreatLens Backend" \
      org.opencontainers.image.description="ThreatLens FastAPI and Celery backend image" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.vendor="ThreatLens contributors" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}"

CMD ["/app/scripts/start-api.sh"]
