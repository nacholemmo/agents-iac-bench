"""Floci lifecycle: restart to a clean, empty emulator before every run."""

from __future__ import annotations

import json
import subprocess
import time

import boto3

from .safety import ENDPOINT, FAKE_KEY, REGION


def _floci(*args: str, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(["floci", "aws", *args], capture_output=True, text=True, timeout=timeout)


def client(service: str):
    return boto3.client(
        service,
        endpoint_url=ENDPOINT,
        region_name=REGION,
        aws_access_key_id=FAKE_KEY,
        aws_secret_access_key=FAKE_KEY,
    )


def version() -> dict:
    out = _floci("version", "-o", "json")
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return {}


def _leftover_lambda_containers() -> list[str]:
    out = subprocess.run(
        ["docker", "ps", "-a", "--filter", "name=^floci-aws-", "--format", "{{.Names}}"],
        capture_output=True, text=True,
    )
    return [n for n in out.stdout.split() if n]


def is_empty() -> list[str]:
    """Return a list of leftover resources (empty list == clean emulator)."""
    left = []
    left += [b["Name"] for b in client("s3").list_buckets().get("Buckets", [])]
    left += client("sqs").list_queues().get("QueueUrls", [])
    left += client("dynamodb").list_tables().get("TableNames", [])
    left += [f["FunctionName"] for f in client("lambda").list_functions().get("Functions", [])]
    left += [t["TopicArn"] for t in client("sns").list_topics().get("Topics", [])]
    return left


def restart(timeout_s: int = 180) -> None:
    """floci stop + start (new container, empty in-memory state) and wait until healthy."""
    _floci("stop")
    # Lambda child containers are normally cleaned at emulator startup; remove stragglers.
    stale = _leftover_lambda_containers()
    if stale:
        subprocess.run(["docker", "rm", "-f", *stale], capture_output=True)
    start = _floci("start", "--detach")
    if start.returncode != 0:
        raise RuntimeError(f"floci start failed: {start.stderr or start.stdout}")
    wait = _floci("wait", "--timeout", f"{timeout_s}s", timeout=timeout_s + 30)
    if wait.returncode != 0:
        raise RuntimeError(f"floci did not become ready: {wait.stderr or wait.stdout}")
    deadline = time.time() + 60
    while True:
        try:
            left = is_empty()
            break
        except Exception:  # endpoint up but a service still warming
            if time.time() > deadline:
                raise
            time.sleep(2)
    if left:
        raise RuntimeError(f"Floci is not empty after restart: {left[:10]}")
