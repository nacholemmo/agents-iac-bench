"""Shared helpers for tasks/*/verify.py. Behavioural checks against Floci only (never real AWS)."""

from __future__ import annotations

import json
import sys
import time
import urllib.request

import boto3
from botocore.config import Config

ENDPOINT = "http://localhost:4566"
_KW = dict(endpoint_url=ENDPOINT, region_name="us-east-1",
           aws_access_key_id="test", aws_secret_access_key="test")


def client(service: str):
    cfg = Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3},
                 read_timeout=120, connect_timeout=10)
    return boto3.client(service, config=cfg, **_KW)


class Fail(Exception):
    pass


def check(cond, msg: str) -> None:
    if not cond:
        raise Fail(msg)


def wait_for(fn, timeout: float = 60, interval: float = 2, what: str = "condition"):
    """Poll fn() until it returns a truthy value; return it or raise Fail."""
    end = time.time() + timeout
    last_err = None
    while time.time() < end:
        try:
            val = fn()
            if val:
                return val
        except Exception as e:  # resource not ready yet
            last_err = e
        time.sleep(interval)
    raise Fail(f"timed out waiting for {what}" + (f" (last error: {last_err})" if last_err else ""))


def queue_url(name: str) -> str:
    return client("sqs").get_queue_url(QueueName=name)["QueueUrl"]


def drain(name: str, seconds: float = 30, stop_when=None) -> list[str]:
    """Receive (and delete) messages from a queue for up to `seconds`; return bodies."""
    sqs, url, bodies = client("sqs"), queue_url(name), []
    end = time.time() + seconds
    while time.time() < end:
        msgs = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, WaitTimeSeconds=2).get("Messages", [])
        for m in msgs:
            bodies.append(m["Body"])
            sqs.delete_message(QueueUrl=url, ReceiptHandle=m["ReceiptHandle"])
        if stop_when and any(stop_when(b) for b in bodies):
            break
    return bodies


def invoke(function: str, payload: dict | None = None) -> tuple[dict, object]:
    """Invoke a Lambda synchronously; return (raw response meta, decoded payload)."""
    res = client("lambda").invoke(FunctionName=function, Payload=json.dumps(payload or {}).encode())
    raw = res["Payload"].read().decode()
    check("FunctionError" not in res, f"{function} raised an error: {raw[:500]}")
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        body = raw
    return res, body


def unwrap_body(resp):
    """Accept either a plain JSON result or an API-Gateway-style {statusCode, body} result."""
    if isinstance(resp, dict) and "body" in resp and "statusCode" in resp:
        body = resp["body"]
        return json.loads(body) if isinstance(body, str) else body
    return resp


def http_get(url: str, timeout: float = 60) -> tuple[int, str, str]:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("content-type", ""), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("content-type", ""), e.read().decode(errors="replace")


def empty_bucket(bucket: str) -> None:
    """Remove every object/version the check uploaded, so terraform destroy is not blocked by us."""
    s3 = client("s3")
    try:
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
            objs = [{"Key": v["Key"], "VersionId": v["VersionId"]}
                    for v in page.get("Versions", []) + page.get("DeleteMarkers", [])]
            if objs:
                s3.delete_objects(Bucket=bucket, Delete={"Objects": objs})
    except Exception:
        pass


def tags_of_queue(name: str) -> dict:
    return client("sqs").list_queue_tags(QueueUrl=queue_url(name)).get("Tags", {})


def main(fn) -> None:
    """Run a check function; exit 0 on success, 1 on failure, printing the reason."""
    workdir = sys.argv[1] if len(sys.argv) > 1 else "."
    try:
        fn(workdir)
    except Fail as e:
        print(f"FAIL: {e}")
        sys.exit(1)
    except Exception as e:  # missing resource, wrong type, etc.
        print(f"FAIL: {type(e).__name__}: {e}")
        sys.exit(1)
    print("PASS")
    sys.exit(0)
