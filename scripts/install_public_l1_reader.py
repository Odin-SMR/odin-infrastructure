"""Install the public reader on the API host, using content-addressed artifacts."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

import boto3


ACCOUNT = "991049544436"
REGION = "eu-north-1"
BUCKET = "odinmigrationpilot-archiveda4cb258-mdar5rkjyykn"
ROOT = Path("/opt/odin-public-l1")
SERVICE = "odin-public-l1"


def install(s3, kind, digest):
    dest = ROOT / f"{kind}-{digest}"
    if dest.exists():
        return dest
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        archive = Path(temp) / "bundle.tar.gz"
        s3.download_file(
            BUCKET,
            f"code/public-l1-{kind}-{digest}.tar.gz",
            str(archive),
            ExtraArgs={"ExpectedBucketOwner": ACCOUNT},
        )
        with archive.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError(f"{kind} artifact integrity mismatch")
        # The runtime tar is a docker export of the separately built Linux
        # root filesystem. Preserve its native symlinks inside its own root.
        unpacked = Path(temp) / "unpacked"
        unpacked.mkdir()
        subprocess.run(
            [
                "tar",
                "--extract",
                "--gzip",
                "--no-same-owner",
                "--file",
                archive,
                "-C",
                unpacked,
            ],
            check=True,
        )
        unpacked.rename(dest)
    return dest


def main():
    parser = argparse.ArgumentParser()
    for field in ("runtime", "application", "catalog", "summary"):
        parser.add_argument(f"--{field}-sha256", required=True, type=sha256_arg)
    parser.add_argument("--catalog-prefix", required=True)
    parser.add_argument("--summary-release", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"public-serving/[a-zA-Z0-9._-]+", args.catalog_prefix):
        raise ValueError("Invalid catalog prefix")
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", args.summary_release):
        raise ValueError("Invalid summary release")
    session = boto3.Session(region_name=REGION)
    identity = session.client("sts").get_caller_identity()
    if (
        identity["Account"] != ACCOUNT
        or ":assumed-role/OdinMigrationPilot-ApiRole" not in identity["Arn"]
    ):
        raise RuntimeError("The public reader must run on the Odin API host")
    s3 = session.client("s3")
    ROOT.mkdir(mode=0o755, exist_ok=True)
    runtime = install(s3, "runtime", args.runtime_sha256)
    application = install(s3, "application", args.application_sha256)
    for path in ("app", "cache"):
        (runtime / path).mkdir(exist_ok=True)
    cache = Path("/var/cache/odin-public-l1")
    cache.mkdir(exist_ok=True)
    cache.chmod(0o700)
    os.chown(cache, 65534, 65534)
    unit = f"""[Unit]
Description=Odin public Level 1 S3 reader
After=network-online.target
[Service]
User=65534
Group=65534
RootDirectory={runtime}
MountAPIVFS=true
BindReadOnlyPaths={application}:/app /etc/resolv.conf:/etc/resolv.conf /etc/hosts:/etc/hosts
BindPaths={cache}:/cache
WorkingDirectory=/app
Environment=PATH=/opt/odin-venv/bin:/usr/local/bin:/usr/bin:/bin
Environment=PYTHONPATH=/app/src
Environment=PYTHONUNBUFFERED=1
Environment=OPENBLAS_NUM_THREADS=1
Environment=OMP_NUM_THREADS=1
Environment=MPLCONFIGDIR=/cache/matplotlib
Environment=AWS_DEFAULT_REGION={REGION}
Environment=ODIN_PUBLIC_BASE_URL=https://odin-smr.org
Environment=ODIN_PUBLIC_ARCHIVE_KIND=export
Environment=ODIN_PUBLIC_CACHE_DIR=/cache/archive
Environment=ODIN_PUBLIC_MANIFEST_URI=s3://{BUCKET}/{args.catalog_prefix}/manifest.json
Environment=ODIN_PUBLIC_SOURCE_URI=s3://{BUCKET}/releases/pgfull-20261003-a/manifest.json
Environment=ODIN_PUBLIC_MANIFEST_SHA256={args.catalog_sha256}
Environment=ODIN_MIGRATION_REGION={REGION}
Environment=ODIN_MIGRATION_EXPECTED_ACCOUNT={ACCOUNT}
Environment=ODIN_MIGRATION_MAX_CACHE_BYTES=12884901888
Environment=ODIN_CALENDAR_BUCKET=odin-smr-ui
Environment=ODIN_CALENDAR_PREFIX=level1-data/{args.summary_release}
Environment=ODIN_CALENDAR_RELEASE={args.summary_release}
Environment=ODIN_CALENDAR_MANIFEST_SHA256={args.summary_sha256}
UMask=0077
NoNewPrivileges=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/cache
PrivateTmp=true
MemoryMax=4608M
Restart=on-failure
RestartSec=5
ExecStart=/opt/odin-venv/bin/gunicorn --config /dev/null --bind 0.0.0.0:8002 --workers 1 --threads 3 --timeout 120 'odinapi.migration.public_api:create_app()'
[Install]
WantedBy=multi-user.target
"""
    target = Path(f"/etc/systemd/system/{SERVICE}.service")
    if not target.is_file() or target.read_text() != unit:
        tmp = target.with_suffix(".service.tmp")
        tmp.write_text(unit)
        tmp.replace(target)
        subprocess.run(["systemctl", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "restart", SERVICE], check=True)
    subprocess.run(["systemctl", "enable", "--now", SERVICE], check=True)


def sha256_arg(value):
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError("expected SHA-256")
    return value


if __name__ == "__main__":
    main()
