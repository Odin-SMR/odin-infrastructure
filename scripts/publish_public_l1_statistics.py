"""Publish the December 2026 Level 1 statistics snapshot and its Lambda package."""

import argparse
import base64
import hashlib
import json
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from package_public_l1 import PINS, package_statistics, verify


ACCOUNT = "991049544436"
REGION = "eu-north-1"
ARCHIVE = "odinmigrationpilot-archiveda4cb258-mdar5rkjyykn"


def put_verified(s3, bucket, key, data, content_type, cache):
    checksum = base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")
    target = {"Bucket": bucket, "Key": key, "ExpectedBucketOwner": ACCOUNT}
    try:
        s3.put_object(
            **target,
            Body=data,
            IfNoneMatch="*",
            ChecksumSHA256=checksum,
            ContentType=content_type,
            CacheControl=cache,
        )
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
            raise
    response = s3.get_object(**target)
    with response["Body"] as body:
        if response["ContentLength"] != len(data) or body.read(len(data) + 1) != data:
            raise ValueError(f"{bucket}/{key} readback differs from supplied bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "snapshot", type=Path, help="directory containing manifest.json"
    )
    args = parser.parse_args()
    pins = json.loads(PINS.read_bytes())
    raw = verify(
        (args.snapshot / "manifest.json").read_bytes(),
        pins["summary_sha256"],
        "summary manifest",
    )
    manifest = json.loads(raw)
    if manifest["release_id"] != pins["summary_release"]:
        raise ValueError("unexpected summary release")
    session = boto3.Session(profile_name="odin", region_name=REGION)
    if session.client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise ValueError("unexpected AWS account")
    s3 = session.client("s3")
    zip_bytes = package_statistics(pins)
    code_key = f"code/public-stats-{pins['statistics_zip_sha256']}.zip"
    put_verified(s3, ARCHIVE, code_key, zip_bytes, "application/zip", "private")

    prefix = f"level1-data/{manifest['release_id']}"
    cache = "public,max-age=31536000,immutable"
    for ref in [
        manifest["annual"],
        manifest["totals"],
        *manifest["monthly"].values(),
        *manifest["calendar"].values(),
    ]:
        key = ref["key"]
        data = verify((args.snapshot / key).read_bytes(), ref["sha256"], key)
        if len(data) != ref["size_bytes"]:
            raise ValueError(f"{key} size differs from the manifest")
        put_verified(
            s3, "odin-smr-ui", f"{prefix}/{key}", data, "application/json", cache
        )
    put_verified(
        s3, "odin-smr-ui", f"{prefix}/manifest.json", raw, "application/json", cache
    )
    print(
        f"Verified s3://{ARCHIVE}/{code_key} and s3://odin-smr-ui/{prefix}/manifest.json"
    )


if __name__ == "__main__":
    main()
