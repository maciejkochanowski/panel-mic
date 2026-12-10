# syntax=docker/dockerfile:1
#
# Panel-MIC 3.1.0 with every dependency fixed.
#
# Build from the root of the repository, with the two release files in dist/:
#   dist/panel_mic-3.1.0-py3-none-any.whl
#   dist/panel_mic-3.1.0.tar.gz
#   docker build -f docker/Dockerfile -t panel-mic:3.1.0 .
#
# The build installs the released wheel, checked by its SHA-256, and runs the full
# test suite of the released source against it. The image is not produced unless
# 1,209 tests pass, none fails, and the 19 skipped are only those that need what the
# image does not hold: Playwright, Chrome or Chromium, LibreOffice, mpmath, the public
# AMRgen export (GPL-3.0, never copied into the release; PANEL_MIC_PUBLIC_SWIN), or a git
# checkout (the check of SOURCE_MANIFEST.json; the image tests the unpacked source release).

ARG BASE=python:3.12.14-slim-trixie@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f

FROM ${BASE} AS base
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONUNBUFFERED=1
COPY docker/requirements.txt /tmp/requirements.txt
COPY dist/panel_mic-3.1.0-py3-none-any.whl /tmp/
RUN echo "61bb05baa49cc789643ef28688f3ba250b867320c69123b3a9ada9588dfdfff5  /tmp/panel_mic-3.1.0-py3-none-any.whl" | sha256sum -c - \
 && python -m pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/requirements.txt \
 && python -m pip install --no-deps --no-index /tmp/panel_mic-3.1.0-py3-none-any.whl \
 && python -m pip check \
 && rm /tmp/panel_mic-3.1.0-py3-none-any.whl /tmp/requirements.txt

FROM base AS test
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
# Node.js runs the calculator page script in one of the tests.
RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs \
 && rm -rf /var/lib/apt/lists/*
COPY docker/requirements-test.txt /tmp/requirements-test.txt
RUN python -m pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/requirements-test.txt
COPY dist/panel_mic-3.1.0.tar.gz /tmp/
RUN echo "2b76a580b51c660958940c1c8dde7bc952536f3e35eec7de654278bc214e6969  /tmp/panel_mic-3.1.0.tar.gz" | sha256sum -c - \
 && mkdir /release \
 && tar -xzf /tmp/panel_mic-3.1.0.tar.gz -C /release --strip-components=1 \
 && rm /tmp/panel_mic-3.1.0.tar.gz
WORKDIR /release
# pythonpath=. keeps src/ off the import path, so the tests import the installed wheel;
# they still read the example and reference files of src/.
RUN python -c "import panel_mic; assert '/site-packages/' in panel_mic.__file__, panel_mic.__file__; print('Panel-MIC', panel_mic.__version__, 'from', panel_mic.__file__)" \
 && python -m pytest -p no:cacheprovider -o pythonpath=. -rs | tee /test-report.txt \
 && grep -q "1209 passed, 19 skipped" /test-report.txt \
 && ! grep -Eq "[0-9]+ (failed|errors?)" /test-report.txt \
 && ! grep "^SKIPPED" /test-report.txt | grep -Ev "playwright|Chrome or Chromium|LibreOffice|mpmath|PANEL_MIC_PUBLIC_SWIN|git checkout"

FROM base AS runtime
LABEL org.opencontainers.image.title="Panel-MIC" \
      org.opencontainers.image.version="3.1.0" \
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
