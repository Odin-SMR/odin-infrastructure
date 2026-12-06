"""Offline checks for the public ALB statistics target and its release package."""

import hashlib
import io
import json
from unittest.mock import Mock

from odin_infrastructure import public_l1_statistics as stats


def test_pinned_monthly_snapshot_and_integrity_failure(monkeypatch):
    monthly = b'{"Data":{"1":[[1,42]]},"Months":[1],"Year":2015}'
    manifest = json.dumps(
        {
            "schema_version": "odin.l1-statistics-snapshot/v1",
            "release_id": "release",
            "monthly": {
                "2015": {
                    "key": "2015.json",
                    "sha256": hashlib.sha256(monthly).hexdigest(),
                    "size_bytes": len(monthly),
                }
            },
        }
    ).encode()
    for key, value in {
        "ACCOUNT": "account",
        "BUCKET": "summary",
        "PREFIX": "prefix",
        "RELEASE": "release",
        "MANIFEST_SHA256": hashlib.sha256(manifest).hexdigest(),
    }.items():
        monkeypatch.setenv(key, value)
    objects = {"prefix/manifest.json": manifest, "prefix/2015.json": monthly}

    def get_object(Bucket, Key, ExpectedBucketOwner):
        assert (Bucket, ExpectedBucketOwner) == ("summary", "account")
        data = objects[Key]
        return {"ContentLength": len(data), "Body": io.BytesIO(data)}

    s3 = Mock()
    s3.get_object.side_effect = get_object
    monkeypatch.setattr(stats, "store", lambda: s3)
    event = {
        "httpMethod": "GET",
        "path": "/rest_api/v5/statistics/freqmode/timeline/",
        "multiValueHeaders": {},
        "multiValueQueryStringParameters": {"year": ["2015"]},
    }
    stats.read_json.cache_clear()
    try:
        response = stats.handler(event, None)
        assert response["statusCode"] == 200
        assert response["multiValueHeaders"]["x-odin-source"] == ["s3-statistics"]
        assert json.loads(response["body"]) == json.loads(monthly)
        objects["prefix/2015.json"] = monthly.replace(b"42", b"43")
        stats.read_json.cache_clear()
        assert stats.handler(event, None)["statusCode"] == 503
    finally:
        stats.read_json.cache_clear()
