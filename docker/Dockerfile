# syntax=docker/dockerfile:1
#
# Panel-MIC with every dependency fixed: Python, NumPy, SciPy and openpyxl.
#
# Build from the root of the repository, with the two release files in dist/ and their SHA-256 from
# SHA256SUMS.txt of the release:
#   docker build -f docker/Dockerfile -t panel-mic:3.1.3 \
#     --build-arg VERSION=3.1.3 \
#     --build-arg WHEEL_SHA256=<SHA-256 of dist/panel_mic-3.1.3-py3-none-any.whl> \
#     --build-arg SDIST_SHA256=<SHA-256 of dist/panel_mic-3.1.3.tar.gz> .
# .github/workflows/docker.yml passes these from the files it builds the image of.
#
# The build installs the released wheel, checked by its SHA-256, and runs the full test suite of the released
# source against it. The image is not produced unless the tests give TESTS below, none fails, and every skipped
# test needs what the image does not hold: Playwright, Chrome or Chromium, LibreOffice, mpmath, the public AMRgen
# export (GPL-3.0, never copied into the release; PANEL_MIC_PUBLIC_SWIN), or a git checkout (the check of
# SOURCE_MANIFEST.json; the image tests the unpacked source release). TESTS belongs to one version: a build of
# another version stops at the count until it is updated here.

ARG BASE=python:3.12.14-slim-trixie@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f

FROM ${BASE} AS base
ARG VERSION
ARG WHEEL_SHA256
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONUNBUFFERED=1
COPY docker/requirements.txt /tmp/requirements.txt
COPY dist/panel_mic-${VERSION}-py3-none-any.whl /tmp/
RUN test -n "${VERSION}" && test -n "${WHEEL_SHA256}" \
 && echo "${WHEEL_SHA256}  /tmp/panel_mic-${VERSION}-py3-none-any.whl" | sha256sum -c - \
 && python -m pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/requirements.txt \
 && python -m pip install --no-deps --no-index /tmp/panel_mic-${VERSION}-py3-none-any.whl \
 && python -m pip check \
 && rm /tmp/panel_mic-${VERSION}-py3-none-any.whl /tmp/requirements.txt

FROM base AS test
ARG VERSION
ARG SDIST_SHA256
ARG TESTS="1228 passed, 19 skipped"
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
# Node.js runs the calculator page script in one of the tests.
RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs \
 && rm -rf /var/lib/apt/lists/*
COPY docker/requirements-test.txt /tmp/requirements-test.txt
RUN python -m pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/requirements-test.txt
COPY dist/panel_mic-${VERSION}.tar.gz /tmp/
RUN test -n "${SDIST_SHA256}" \
 && echo "${SDIST_SHA256}  /tmp/panel_mic-${VERSION}.tar.gz" | sha256sum -c - \
 && mkdir /release \
 && tar -xzf /tmp/panel_mic-${VERSION}.tar.gz -C /release --strip-components=1 \
 && rm /tmp/panel_mic-${VERSION}.tar.gz
WORKDIR /release
# pythonpath=. keeps src/ off the import path, so the tests import the installed wheel;
# they still read the example and reference files of src/.
RUN python -c "import panel_mic; assert '/site-packages/' in panel_mic.__file__, panel_mic.__file__; assert panel_mic.__version__ == '${VERSION}', panel_mic.__version__; print('Panel-MIC', panel_mic.__version__, 'from', panel_mic.__file__)" \
 && python -m pytest -p no:cacheprovider -o pythonpath=. -rs | tee /test-report.txt \
 && grep -q "${TESTS}" /test-report.txt \
 && ! grep -Eq "[0-9]+ (failed|errors?)" /test-report.txt \
 && ! grep "^SKIPPED" /test-report.txt | grep -Ev "playwright|Chrome or Chromium|LibreOffice|mpmath|PANEL_MIC_PUBLIC_SWIN|git checkout"

FROM base AS runtime
ARG VERSION
LABEL org.opencontainers.image.title="Panel-MIC" \
      org.opencontainers.image.version="${VERSION}" \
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
