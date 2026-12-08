# Panel-MIC 3.0.0 in Docker

The Docker image runs Panel-MIC 3.0.0 with fixed versions of Python and of every library: Python 3.12.14, SciPy 1.18.1 and NumPy 2.5.5, the versions of the Linux test run of the release, and openpyxl 3.1.5 for Excel tables. It gives the same results whatever happens to these libraries later, and it needs no Python installation.

## Load the image

The image is distributed as a file with the release:

- `panel-mic_3.0.0_docker_linux-amd64.tar.gz` for most computers, including Windows PCs and Intel Macs;
- `panel-mic_3.0.0_docker_linux-arm64.tar.gz` for Apple silicon Macs and ARM servers.

Install Docker Desktop (Windows, macOS) or Docker Engine (Linux), then load the file:

```
docker load --input panel-mic_3.0.0_docker_linux-amd64.tar.gz
```

`docker image ls` then lists `panel-mic` with the tag `3.0.0`. Loading from the file needs no internet connection.

## Run it

The image starts `panel-mic`, and everything after the image name is passed to it. Mount the folder with your tables as `/data`:

```
docker run --rm -v "$PWD:/data" panel-mic:3.0.0 analyse readings.csv --panels panels.json --iid
```

In Windows PowerShell write `-v "${PWD}:/data"`. Files named with `--output` are written to the same folder; on Linux, add `--user "$(id -u):$(id -g)"` so that they belong to you. `docker run --rm panel-mic:3.0.0 --help` lists the commands, and `docs/GUIDE.md` explains every option and every column of the output.

The examples of the release are inside the image:

```
docker run --rm panel-mic:3.0.0 analyse /usr/share/doc/panel-mic/examples/json/table4_within_spain_2016_STR.json
```

## What was checked

The build installs the release wheel `panel_mic-3.0.0-py3-none-any.whl` (SHA-256 226dc48d2fef0fa02834bd0c3cd6596dd5ee70a95443293c0e6cd5698752b867) and the libraries in `requirements.txt`, each checked by its SHA-256, and runs the 659 tests of the release source (`panel_mic-3.0.0.tar.gz`, SHA-256 4222f86ab58711e7e9bf3229f5c1f2d39799bde390105e126fc7563da1b1363e) against them. The image is produced only if all 659 tests pass, with none skipped. Their report is kept in the image:

```
docker run --rm --entrypoint cat panel-mic:3.0.0 /usr/share/doc/panel-mic/test-report.txt
```

The workflow that builds the image (`.github/workflows/docker.yml`) then removes it, loads it again from the saved file and checks that the Table 4 examples give the same output on amd64, on arm64 and with the wheel installed without Docker.

## Build it again

Put the two release files in `dist/` and run, from the root of the repository:

```
docker build -f docker/Dockerfile -t panel-mic:3.0.0 .
```

The base image is fixed by its digest and the libraries by their hashes. A rebuild downloads them from Docker Hub and PyPI; the saved image files need neither.
