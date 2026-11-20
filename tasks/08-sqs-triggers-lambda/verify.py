import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import json
import uuid


def run(_):
    s3, sqs = client("s3"), client("sqs")
    job_id = f"verify-{uuid.uuid4().hex[:12]}"
    try:
        sqs.send_message(QueueUrl=queue_url("jobs"), MessageBody=json.dumps({"job_id": job_id, "payload": "hi"}))

        def obj():
            return s3.get_object(Bucket="job-results", Key=f"{job_id}.json")["Body"].read()

        body = wait_for(obj, 90, interval=3, what=f"job-results/{job_id}.json")
        check(job_id in body.decode(), "result object does not contain the original message")
    finally:
        empty_bucket("job-results")


main(run)
