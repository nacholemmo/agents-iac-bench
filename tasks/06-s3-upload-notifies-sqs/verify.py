import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import json
import uuid


def run(_):
    s3 = client("s3")
    key = f"verify/{uuid.uuid4()}.csv"
    try:
        s3.put_object(Bucket="incoming-files", Key=key, Body=b"a,b\n1,2\n")
        bodies = drain("incoming-files-events", 45, stop_when=lambda b: key in b)
        hit = [b for b in bodies if key in b]
        check(hit, "no message for the uploaded object in `incoming-files-events`")
        rec = json.loads(hit[0])
        if "Message" in rec and "Records" not in rec:  # tolerate S3 -> SNS -> SQS wrapping
            rec = json.loads(rec["Message"])
        check(rec["Records"][0]["eventName"].startswith("ObjectCreated"), "event is not ObjectCreated")
    finally:
        empty_bucket("incoming-files")


main(run)
