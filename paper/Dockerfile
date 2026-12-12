# check=skip=FromPlatformFlagConstDisallowed
# (the line above tells the build check that the fixed platform is intended: the images are for linux/amd64 only)
#
# Container images for rerunning the analysis of S2 File with reproduce.py.
#
# Two targets, both for linux/amd64 only:
#
#   analysis  (default)  the environment of the paper (Python 3.13.18, requirements_analysis.lock.txt); at
#                        /opt/cluster-python, the interpreter and packages of the clustered-sampling study
#                        (Python 3.13.15, requirements_cluster.lock.txt), which the preflight of the study uses;
#                        and at /opt/page-python, Python 3.12.13 (requirements_page.lock.txt), which builds S1 File
#                        only, as the page of the Panel-MIC 3.1.0 release was built.
#                        "docker run IMAGE" with no option gives a complete standard run.
#   cluster              the environment of the clustered-sampling study alone, for --mode full-cluster.
#
#   docker build --platform linux/amd64 --target analysis -t panel-mic-paper:analysis .
#   docker build --platform linux/amd64 --target cluster  -t panel-mic-paper:cluster  .
#
# What is pinned: both base images by digest (Debian 13 "trixie", glibc 2.41), every Python package by the
# SHA-256 of its file (pip --require-hashes), the Panel-MIC wheel and the font package by SHA-256.
# Two builds give images with the same files (the compiled Python files included, because SOURCE_DATE_EPOCH is
# set while pip installs, for that command only); the image identifiers still differ, because the layers
# record the time of the build.
# Liberation Sans comes from the Debian package fonts-liberation 1:2.1.5-3 (the version of Debian 13), fetched
# from the dated archive snapshot.debian.org; the figure scripts need Arial or Liberation Sans.
#
# Author: Maciej Kochanowski. Licence: MIT (see LICENSE).

# python:3.13.18-slim-trixie and python:3.13.15-slim-trixie as published on Docker Hub (index digests, read on
# 9 December 2026; their linux/amd64 images are sha256:e123d49d13f666b842ae2b925bf30703910481c67c89edc0a6b42e09d2b2168d
# and sha256:37134a49d21d2120e4c4d73bb76f8a4ab9aef31f096f7ec2ead48c2feead4332), and python:3.12.13-slim-trixie
# (index digest read on 11 December 2026; linux/amd64 image
# sha256:d657ab0ade19f404a6ccc883ab399540de667aff751748ce23c07330c5a89e64).
ARG PYTHON_ANALYSIS=python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ARG PYTHON_CLUSTER=python:3.13.15-slim-trixie@sha256:7c61056e61ac89e852de05f3dc6fa51a6dd2181797bceed46aa725dd7cb2cd3b
ARG PYTHON_PAGE=python:3.12.13-slim-trixie@sha256:229a2c5bfa27522db7815ea81f9bed70af17ccb9de9fc7ad142b1877b5830d36


# ---------------------------------------------------------------------------------------------------------
# Liberation Sans: the pinned Debian package, checked by SHA-256 and unpacked (not used as a final image).
FROM --platform=linux/amd64 ${PYTHON_CLUSTER} AS fonts
ARG FONT_DEB_URL=https://snapshot.debian.org/archive/debian/20230713T211109Z/pool/main/f/fonts-liberation/fonts-liberation_2.1.5-3_all.deb
ARG FONT_DEB_SHA256=3d5c47480067b9615f6bf9b0eda6eefcab9d837af609827015445e8e759b5b8c
RUN python3 -c "import hashlib, sys, urllib.request; \
data = urllib.request.urlopen(urllib.request.Request(sys.argv[1], headers={'User-Agent': 'panel-mic-paper-build'}), timeout=300).read(); \
digest = hashlib.sha256(data).hexdigest(); \
sys.exit('fonts-liberation: SHA-256 ' + digest + ', expected ' + sys.argv[2]) if digest != sys.argv[2] else open('/tmp/fonts-liberation.deb', 'wb').write(data)" \
        "$FONT_DEB_URL" "$FONT_DEB_SHA256" \
 && dpkg-deb -x /tmp/fonts-liberation.deb /fonts \
 && test -f /fonts/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf \
 && rm /tmp/fonts-liberation.deb


# ---------------------------------------------------------------------------------------------------------
# The S2 tree as the images hold it: readable by every user, writable by none (not used as a final image).
FROM --platform=linux/amd64 ${PYTHON_CLUSTER} AS tree
COPY LICENSE README.md reproduce.py \
     requirements_analysis.txt requirements_cluster.txt requirements_page.txt \
     requirements_analysis.lock.txt requirements_cluster.lock.txt requirements_page.lock.txt \
     panel_mic-3.1.0-py3-none-any.whl panel_mic-3.1.0.tar.gz /s2/
COPY reproduce /s2/reproduce
COPY tests /s2/tests
COPY data /s2/data
COPY work /s2/work
RUN find /s2 -name __pycache__ -prune -exec rm -rf {} + \
 && rm -rf /s2/data/cryptic /s2/data/spain_pdf /s2/reproduce_report /s2/.pytest_cache \
 && chmod -R u=rwX,go=rX /s2


# ---------------------------------------------------------------------------------------------------------
# The environment of the clustered-sampling study: Python 3.13.15 with the packages of requirements_cluster.txt.
FROM --platform=linux/amd64 ${PYTHON_CLUSTER} AS cluster-python
ARG PANEL_MIC_WHEEL_SHA256=d87e181ec869616c15cb142bef7cf39ab7508202d0ec0f7b2590d28584f1ccec
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore
COPY requirements_cluster.lock.txt panel_mic-3.1.0-py3-none-any.whl /tmp/build/
RUN echo "${PANEL_MIC_WHEEL_SHA256}  /tmp/build/panel_mic-3.1.0-py3-none-any.whl" | sha256sum -c - \
 && export SOURCE_DATE_EPOCH=1767225600 \
 && python3 -m pip install --require-hashes --only-binary=:all: -r /tmp/build/requirements_cluster.lock.txt \
 && python3 -m pip install --no-deps /tmp/build/panel_mic-3.1.0-py3-none-any.whl \
 && python3 -m pip check \
 && python3 -c "import platform; assert platform.python_version() == '3.13.15', platform.python_version()" \
 && rm -rf /tmp/build /root/.cache


# ---------------------------------------------------------------------------------------------------------
# The interpreter that builds S1 File (work/hp/build_page.py): Python 3.12.13 with the packages of
# requirements_page.txt. The page holds the error messages of the json module of the Python that builds it, and
# those of Python 3.13 differ from those of 3.12, with which the page of the Panel-MIC 3.1.0 release was built.
FROM --platform=linux/amd64 ${PYTHON_PAGE} AS page-python
ARG PANEL_MIC_WHEEL_SHA256=d87e181ec869616c15cb142bef7cf39ab7508202d0ec0f7b2590d28584f1ccec
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore
COPY requirements_page.lock.txt panel_mic-3.1.0-py3-none-any.whl /tmp/build/
RUN echo "${PANEL_MIC_WHEEL_SHA256}  /tmp/build/panel_mic-3.1.0-py3-none-any.whl" | sha256sum -c - \
 && export SOURCE_DATE_EPOCH=1767225600 \
 && python3 -m pip install --require-hashes --only-binary=:all: -r /tmp/build/requirements_page.lock.txt \
 && python3 -m pip install --no-deps /tmp/build/panel_mic-3.1.0-py3-none-any.whl \
 && python3 -m pip check \
 && python3 -c "import platform; assert platform.python_version() == '3.12.13', platform.python_version()" \
 && rm -rf /tmp/build /root/.cache


# ---------------------------------------------------------------------------------------------------------
# Target cluster: the clustered-sampling study from zero.
#   docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/reproduce_report:/report" panel-mic-paper:cluster --workers 16
# With no option the image prints the options and runs nothing (the study takes about 29 core-hours).
FROM cluster-python AS cluster
LABEL org.opencontainers.image.title="panel-mic-paper, clustered-sampling study" \
      org.opencontainers.image.description="Environment of the clustered-sampling study of S2 File (Python 3.13.15) with reproduce.py" \
      org.opencontainers.image.source="https://github.com/maciejkochanowski/panel-mic" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.authors="Maciej Kochanowski"
COPY --from=fonts /fonts/usr/share/fonts/truetype/liberation /usr/share/fonts/truetype/liberation
COPY --from=fonts /fonts/usr/share/doc/fonts-liberation /usr/share/doc/fonts-liberation
# The images run as user 1000. /report is writable by every user, so that "docker run --user UID:GID" works too.
RUN useradd --uid 1000 --user-group --create-home --shell /usr/sbin/nologin runner \
 && mkdir /report /cluster-assets \
 && chown runner:runner /report \
 && chmod 1777 /report
COPY --from=tree /s2 /s2
ENV PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib
USER runner
WORKDIR /s2
VOLUME ["/report"]
STOPSIGNAL SIGINT
ENTRYPOINT ["python3", "/s2/reproduce.py", "--mode", "full-cluster", "--out", "/report"]
CMD ["--help"]


# ---------------------------------------------------------------------------------------------------------
# Target analysis (default): a complete standard run.
#   docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/reproduce_report:/report" panel-mic-paper:analysis
FROM --platform=linux/amd64 ${PYTHON_ANALYSIS} AS analysis
LABEL org.opencontainers.image.title="panel-mic-paper, analysis" \
      org.opencontainers.image.description="Environment of the paper (Python 3.13.18), of its clustered-sampling study (Python 3.13.15) and of S1 File (Python 3.12.13) with reproduce.py" \
      org.opencontainers.image.source="https://github.com/maciejkochanowski/panel-mic" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.authors="Maciej Kochanowski"
ARG PANEL_MIC_WHEEL_SHA256=d87e181ec869616c15cb142bef7cf39ab7508202d0ec0f7b2590d28584f1ccec
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore
COPY requirements_analysis.lock.txt panel_mic-3.1.0-py3-none-any.whl /tmp/build/
RUN echo "${PANEL_MIC_WHEEL_SHA256}  /tmp/build/panel_mic-3.1.0-py3-none-any.whl" | sha256sum -c - \
 && export SOURCE_DATE_EPOCH=1767225600 \
 && python3 -m pip install --require-hashes --only-binary=:all: -r /tmp/build/requirements_analysis.lock.txt \
 && python3 -m pip install --no-deps /tmp/build/panel_mic-3.1.0-py3-none-any.whl \
 && python3 -m pip check \
 && python3 -c "import platform; assert platform.python_version() == '3.13.18', platform.python_version()" \
 && rm -rf /tmp/build /root/.cache
# The interpreter and packages of the clustered-sampling study, copied whole from the stage above. The official
# Python images are built so that the interpreter finds its own library next to itself, so the copy at another
# path is a separate, complete Python 3.13.15; the build stops here if it is not.
COPY --from=cluster-python /usr/local /opt/cluster-python
RUN /opt/cluster-python/bin/python3 -c "import platform, sys, numpy, scipy, pandas, pyarrow, mpmath, matplotlib, panel_mic; \
assert platform.python_version() == '3.13.15', platform.python_version(); \
assert sys.prefix == '/opt/cluster-python', sys.prefix; \
assert all(m.__file__.startswith('/opt/cluster-python/') for m in (numpy, scipy, pandas, pyarrow, mpmath, matplotlib, panel_mic))" \
 && /opt/cluster-python/bin/python3 -m pip check
# The interpreter that builds S1 File, copied whole in the same way (Python 3.12.13).
COPY --from=page-python /usr/local /opt/page-python
RUN /opt/page-python/bin/python3 -c "import platform, sys, numpy, scipy, panel_mic; \
assert platform.python_version() == '3.12.13', platform.python_version(); \
assert sys.prefix == '/opt/page-python', sys.prefix; \
assert all(m.__file__.startswith('/opt/page-python/') for m in (numpy, scipy, panel_mic))" \
 && /opt/page-python/bin/python3 -m pip check
COPY --from=fonts /fonts/usr/share/fonts/truetype/liberation /usr/share/fonts/truetype/liberation
COPY --from=fonts /fonts/usr/share/doc/fonts-liberation /usr/share/doc/fonts-liberation
# The images run as user 1000. /report and /cryptic are writable by every user, so that
# "docker run --user UID:GID" works too.
RUN useradd --uid 1000 --user-group --create-home --shell /usr/sbin/nologin runner \
 && mkdir /report /cryptic /cluster-assets \
 && chown runner:runner /report /cryptic \
 && chmod 1777 /report /cryptic
COPY --from=tree /s2 /s2
ENV PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg MPLCONFIGDIR=/tmp/matplotlib
USER runner
WORKDIR /s2
# /report receives report.md, report.json and the files kept with them. /cryptic holds the raw CRyPTIC
# files: mount a folder that has them, or leave it empty and they are downloaded into it.
VOLUME ["/report"]
STOPSIGNAL SIGINT
ENTRYPOINT ["python3", "/s2/reproduce.py", "--out", "/report", "--cryptic-dir", "/cryptic", \
            "--cluster-python", "/opt/cluster-python/bin/python3", "--page-python", "/opt/page-python/bin/python3"]
CMD []
