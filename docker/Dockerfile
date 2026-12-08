# syntax=docker/dockerfile:1
#
# Panel-MIC 3.0.0 with every dependency fixed.
#
# Build from the root of the repository, with the two release files in dist/:
#   dist/panel_mic-3.0.0-py3-none-any.whl
#   dist/panel_mic-3.0.0.tar.gz
#   docker build -f docker/Dockerfile -t panel-mic:3.0.0 .
#
# The build installs the released wheel, checked by its SHA-256, and runs the full
# test suite of the released source against it. The image is not produced unless
# all 659 tests pass.

ARG BASE=python:3.12.14-slim-trixie@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f

FROM ${BASE} AS base
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONUNBUFFERED=1
COPY docker/requirements.txt /tmp/requirements.txt
COPY dist/panel_mic-3.0.0-py3-none-any.whl /tmp/
RUN echo "226dc48d2fef0fa02834bd0c3cd6596dd5ee70a95443293c0e6cd5698752b867  /tmp/panel_mic-3.0.0-py3-none-any.whl" | sha256sum -c - \
 && python -m pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/requirements.txt \
 && python -m pip install --no-deps --no-index /tmp/panel_mic-3.0.0-py3-none-any.whl \
 && python -m pip check \
 && rm /tmp/panel_mic-3.0.0-py3-none-any.whl /tmp/requirements.txt

FROM base AS test
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
# Node.js runs the calculator page script in one of the tests.
RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs \
 && rm -rf /var/lib/apt/lists/*
COPY docker/requirements-test.txt /tmp/requirements-test.txt
RUN python -m pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/requirements-test.txt
COPY dist/panel_mic-3.0.0.tar.gz /tmp/
RUN echo "4222f86ab58711e7e9bf3229f5c1f2d39799bde390105e126fc7563da1b1363e  /tmp/panel_mic-3.0.0.tar.gz" | sha256sum -c - \
 && mkdir /release \
 && tar -xzf /tmp/panel_mic-3.0.0.tar.gz -C /release --strip-components=1 \
 && rm -rf /release/src /tmp/panel_mic-3.0.0.tar.gz
WORKDIR /release
# src/ is removed above, so the tests import the installed wheel.
RUN python -c "import panel_mic; assert '/site-packages/' in panel_mic.__file__, panel_mic.__file__; print('Panel-MIC', panel_mic.__version__, 'from', panel_mic.__file__)" \
 && python -m pytest -p no:cacheprovider -rs | tee /test-report.txt \
 && grep -q "659 passed" /test-report.txt \
 && ! grep -Eq "[0-9]+ (skipped|failed|errors?)" /test-report.txt

FROM base AS runtime
LABEL org.opencontainers.image.title="Panel-MIC" \
      org.opencontainers.image.version="3.0.0" \
      org.opencontainers.image.description="Deciding whether MIC90, P95 and P99 lie within the dilution panel, from the counts at the highest tested concentration" \
      org.opencontainers.image.authors="Maciej Kochanowski <maciej.kochanowski@piwet.pulawy.pl>" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/maciejkochanowski/panel-mic"
COPY --from=test /test-report.txt /usr/share/doc/panel-mic/test-report.txt
COPY --from=test /release/examples /usr/share/doc/panel-mic/examples
COPY --from=test /release/LICENSE /release/NOTICE.md /release/README.md /usr/share/doc/panel-mic/
COPY docker/requirements.txt /usr/share/doc/panel-mic/requirements.txt
WORKDIR /data
ENTRYPOINT ["panel-mic"]
CMD ["--help"]
