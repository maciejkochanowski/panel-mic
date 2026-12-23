# Panel-MIC 3.1.4 in Docker

The Docker image runs Panel-MIC 3.1.4 with fixed versions of Python and of every library: Python 3.12.14, SciPy 1.18.1 and NumPy 2.5.5, the versions of the Linux test run of 3.1.0, and openpyxl 3.1.5 for Excel tables. It gives the same results whatever happens to these libraries later, and it needs no Python installation.

## Load the image

The image is distributed as a file with each release, on GitHub and in the Zenodo record of the release (doi:10.5281/zenodo.24989737 names the latest version):

- `panel-mic_3.1.4_docker_linux-amd64.tar.gz` for most computers, including Windows PCs and Intel Macs;
- `panel-mic_3.1.4_docker_linux-arm64.tar.gz` for Apple silicon Macs and ARM servers.

`SHA256SUMS.txt` of the release gives the SHA-256 of each file (`sha256sum --check --ignore-missing SHA256SUMS.txt`). Install Docker Desktop (Windows, macOS) or Docker Engine (Linux), then load the file:

```
docker load --input panel-mic_3.1.4_docker_linux-amd64.tar.gz
```

`docker image ls` then lists `panel-mic` with the tag `3.1.4`. Loading from the file needs no internet connection.

## Run it

The image starts `panel-mic`, and everything after the image name is passed to it. Mount the folder with your tables as `/data`:

```
docker run --rm -v "$PWD:/data" panel-mic:3.1.4 analyse readings.csv --panels panels.json --iid
```

In Windows PowerShell write `-v "${PWD}:/data"`. Files named with `--output` are written to the same folder; on Linux, add `--user "$(id -u):$(id -g)"` so that they belong to you. `docker run --rm panel-mic:3.1.4 --help` lists the commands, and `docs/GUIDE.md` explains every option and every column of the output.

The examples of the release are inside the image:

```
docker run --rm panel-mic:3.1.4 analyse /usr/share/doc/panel-mic/examples/json/outcome_within_spain_2016_STR.json
```

## What was checked

The build installs the release wheel `panel_mic-3.1.4-py3-none-any.whl` and the libraries in `requirements.txt`, each checked by its SHA-256, and runs the tests of the release source (`panel_mic-3.1.4.tar.gz`) against them; the SHA-256 of the two release files come from `SHA256SUMS.txt` of the release. The image is produced only if 1,230 tests pass and none fails. The other 19 are skipped, because they need what the image does not hold: Playwright and Chrome, which drive the calculator page in a browser, LibreOffice, mpmath, the public AMRgen export, which is GPL-3.0 and never copied into the release, and a git checkout, which the check of `SOURCE_MANIFEST.json` needs (the image tests the unpacked source release). Their report is kept in the image:

```
docker run --rm --entrypoint cat panel-mic:3.1.4 /usr/share/doc/panel-mic/test-report.txt
```

The workflow that builds the image (`.github/workflows/docker.yml`, called by `release.yml` before anything is published) then removes it, loads it again from the saved file and checks that the five outcome examples give the same output on amd64, on arm64 and with the wheel installed without Docker.

## Build it again

Put the two release files and `SHA256SUMS.txt` in `dist/` and run, from the root of the repository:

```
docker build -f docker/Dockerfile -t panel-mic:3.1.4 \
  --build-arg VERSION=3.1.4 \
  --build-arg WHEEL_SHA256="$(awk '$2 == "panel_mic-3.1.4-py3-none-any.whl" {print $1}' dist/SHA256SUMS.txt)" \
  --build-arg SDIST_SHA256="$(awk '$2 == "panel_mic-3.1.4.tar.gz" {print $1}' dist/SHA256SUMS.txt)" .
```

The base image is fixed by its digest and the libraries by their hashes. A rebuild downloads them from Docker Hub and PyPI; the saved image files need neither. Running `docker.yml` by hand with a published version builds its image again from the files of that release.
