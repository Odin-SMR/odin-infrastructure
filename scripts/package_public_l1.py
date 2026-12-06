"""Rebuild the digest-pinned public Level 1 application and statistics packages."""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "docs/releases/public-l1-2026-12-06.json"


def verify(data, expected, name):
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"{name} differs from the release digest")
    return data


def package_reader(api, pins):
    result = io.BytesIO()
    with gzip.GzipFile(
        fileobj=result, mode="wb", filename="", mtime=0, compresslevel=9
    ) as compressed:
        with tarfile.open(mode="w", fileobj=compressed) as archive:
            for path in sorted(Path(name) for name in pins["application_files"]):
                name = path.as_posix()
                data = verify(
                    (api / path).read_bytes(), pins["application_files"][name], name
                )
                info = tarfile.TarInfo(name)
                info.mode = 0o644
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    return verify(result.getvalue(), pins["application_sha256"], "application tarball")


def package_statistics(pins):
    name = "public_l1_statistics.py"
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as archive:
        archive.writestr(
            zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)),
            (ROOT / "odin_infrastructure" / name).read_bytes(),
        )
    return verify(result.getvalue(), pins["statistics_zip_sha256"], "statistics zip")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", required=True, type=Path, help="odin-api checkout")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    pins = json.loads(PINS.read_bytes())
    for name, key in [
        ("uv.lock", "runtime_uv_lock_sha256"),
        ("pyproject.toml", "runtime_pyproject_sha256"),
    ]:
        verify((args.api / name).read_bytes(), pins[key], name)
    verify(
        (ROOT / "scripts/install_public_l1_reader.py").read_bytes(),
        pins["installer_sha256"],
        "installer",
    )
    application = package_reader(args.api, pins)
    statistics = package_statistics(pins)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in [
        (f"public-l1-application-{pins['application_sha256']}.tar.gz", application),
        (f"public-stats-{pins['statistics_zip_sha256']}.zip", statistics),
    ]:
        (args.output / name).write_bytes(data)
        print(name)


if __name__ == "__main__":
    main()
