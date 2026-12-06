"""ALB target for both legacy Level 1 statistics resources, backed only by S3."""

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import unquote_plus

import boto3


@lru_cache(maxsize=1)
def store():
    return boto3.client("s3")


@lru_cache(maxsize=128)
def read_json(key, digest, size=None):
    response = store().get_object(
        Bucket=os.environ["BUCKET"],
        Key=f"{os.environ['PREFIX']}/{key}",
        ExpectedBucketOwner=os.environ["ACCOUNT"],
    )
    with response["Body"] as body:
        length = response["ContentLength"]
        if length > 1024 * 1024 or (size is not None and size != length):
            raise ValueError("unexpected statistics object size")
        raw = body.read(length + 1)
    if len(raw) != length or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("unexpected statistics object digest")
    return json.loads(raw)


def load_ref(ref):
    return read_json(ref["key"], ref["sha256"], ref["size_bytes"])


def get_result(manifest, year, timeline, current):
    months = list(range(1, 13))
    if timeline and year is not None:
        ref = manifest["monthly"].get(str(year))
        return load_ref(ref) if ref else {"Data": {}, "Months": months, "Year": year}
    if timeline and current == manifest["as_of_year"]:
        return load_ref(manifest["annual"])
    yearly = load_ref(manifest["totals"])["yearly"]
    years = list(range(2001, current + 1)) if year is None else [year]
    included = [yearly.get(str(y), {}) for y in years]
    modes = sorted(
        {m for group in included for m in group},
        key=lambda m: (m == "null", 0 if m == "null" else int(m)),
    )
    if timeline:
        return {
            "Years": years,
            "Data": {
                m: [[y, g.get(m, 0)] for y, g in zip(years, included)] for m in modes
            },
        }
    data = []
    for mode in modes:
        values = [g[mode] for g in included if g.get(mode) is not None]
        data.append(
            {
                "freqmode": None if mode == "null" else int(mode),
                "sum": sum(values) if values else None,
            }
        )
    return {"Data": data}


def handler(event, context):
    headers = {
        "content-type": "application/json",
        "cache-control": "no-store",
        "access-control-allow-origin": "*",
        "access-control-expose-headers": "X-Odin-Source, X-Odin-Release, X-Odin-Statistics-Manifest-SHA256",
        "x-odin-source": "s3-statistics",
        "x-odin-release": os.environ["RELEASE"],
        "x-odin-statistics-manifest-sha256": os.environ["MANIFEST_SHA256"],
    }

    def respond(status, data):
        body = (
            ""
            if event["httpMethod"] == "HEAD"
            else json.dumps(data, separators=(",", ":"), allow_nan=False)
        )
        if "multiValueHeaders" in event:
            return {
                "statusCode": status,
                "multiValueHeaders": {k: [v] for k, v in headers.items()},
                "body": body,
            }
        return {"statusCode": status, "headers": headers, "body": body}

    route = re.fullmatch(
        r"/rest_api/v[45]/statistics/freqmode(?:/(timeline))?/?", event["path"]
    )
    if not route:
        return respond(404, {"detail": "Unknown statistics route"})
    if event["httpMethod"] == "OPTIONS":
        headers["allow"] = "GET, HEAD, OPTIONS"
        headers["access-control-allow-methods"] = headers["allow"]
        return respond(200, {})
    if event["httpMethod"] not in ("GET", "HEAD"):
        headers["allow"] = "GET, HEAD, OPTIONS"
        return respond(405, {"detail": "Method not allowed"})
    multi = event.get("multiValueQueryStringParameters") or {}
    query = event.get("queryStringParameters") or {}
    raw_year = unquote_plus((multi.get("year") or [query.get("year", "")])[0]).strip()
    if raw_year and not re.fullmatch(r"[0-9]{1,4}", raw_year):
        return respond(400, {"detail": "Year must be an integer from 1 through 9999"})
    year = int(raw_year) if raw_year else None
    if year == 0:
        return respond(400, {"detail": "Year must be an integer from 1 through 9999"})
    try:
        manifest = read_json("manifest.json", os.environ["MANIFEST_SHA256"])
        if (
            manifest["release_id"] != os.environ["RELEASE"]
            or manifest["schema_version"] != "odin.l1-statistics-snapshot/v1"
        ):
            raise ValueError("unexpected statistics release")
        result = get_result(
            manifest, year, bool(route[1]), datetime.now(timezone.utc).year
        )
        return respond(200, result)
    except Exception:
        logging.exception("Could not read the pinned statistics release")
        return respond(
            503, {"detail": "Level 1 statistics are temporarily unavailable"}
        )
