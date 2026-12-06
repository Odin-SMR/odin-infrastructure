# Public Level 1 release of 6 December 2026

The public API reads export `pgfull-20261003-a` through an immutable S3
catalogue and identifies the validation state in the response headers. A second
S3 release, `l1-statistics-2026-bc3a0b2bca9d4c60`, supplies the date calendar
and Level 1 statistics. The ongoing validation worker uses its own process,
role and progress records.

## Reproduce the release packages locally

Use this repository and the Odin API source at tag
`s3-public-l1-source-2baab3e194a9`, commit
`53811e600373b6b048e2a0a75b736f04d45f7390`.
The packager verifies the SHA-256 of every application input, the dependency
lock and project file, the host installer and both output packages. It includes
only the 60 API files listed in the [release record](../releases/public-l1-2026-12-06.json).
Run from this repository on Linux.

```sh
python3 scripts/package_public_l1.py --api ../odin-api --output /tmp/odin-public-l1
```

| Package | Deployed SHA-256 |
| --- | --- |
| Reader application tarball | `2baab3e194a9fd7c6698486937cc5d8edf936670ecf835c0df571e6b60134a81` |
| Statistics Lambda ZIP | `af3f8c0882df76143a0607cb38f20072ce6688f6150994132a484c82ccf166a2` |
| ARM64 root filesystem tarball | `092b9fb4713bf5b89777dd1d460568b8009915e40c0f526f504f596304a14949` |

The immutable ARM64 runtime is stored under
`code/public-l1-runtime-<sha256>.tar.gz` in the archive bucket. The
[Dockerfile](../public-l1-runtime.Dockerfile) documents the Python and uv
image digests, native HDF4 libraries and frozen Python dependency installation.
Use the retained tarball for exact recovery. Building with today's Debian
packages or exporting another container can produce different bytes. For a new
runtime build, the API checkout supplies the Docker context.

```sh
docker buildx build --platform linux/arm64 --load -f public-l1-runtime.Dockerfile -t odin-public-l1-runtime ../odin-api
```

## Service configuration

[OdinPublicLevel1Reader](../public-l1-reader.yaml) forwards the public Level 1
API to port 8002 on the API host at listener priority 125. The
[host installer](../scripts/install_public_l1_reader.py) verifies the API host
role and the SHA-256 of the runtime and application before unpacking them under
`/opt/odin-public-l1`. Its systemd unit is `odin-public-l1.service`. The catalog,
application, runtime and summary SHA-256 arguments and catalog prefix are
derived from the release record. The prefix is `public-serving/export-<catalog_sha256>`.

[OdinPublicLevel1Statistics](../public-l1-statistics.yaml) uses priority 105 for
the v4/v5 frequency mode statistics paths. The Lambda reads only the specified
summary release. Both stacks use an explicit `ServePublic` parameter, set to
`yes` for the live release. Use the existing stack parameters when inspecting
the release. These templates are separate from the shared legacy CDK stack.

The [summary publisher](../scripts/publish_public_l1_statistics.py) accepts
the directory produced by the statistics snapshot builder in
[odin-migrate](https://github.com/Odin-SMR/odin-migrate). It requires boto3,
the `odin` AWS profile and the exact manifest recorded in this release. It
creates missing content-addressed objects, verifies existing content, and checks
every referenced summary object before publishing the manifest. The active
archive and summary are already published. Offline package verification requires
only Python's standard library.
