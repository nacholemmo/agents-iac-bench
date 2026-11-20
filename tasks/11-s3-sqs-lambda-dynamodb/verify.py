import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import uuid


def run(_):
    s3, ddb = client("s3"), client("dynamodb")
    key = f"2026/verify-{uuid.uuid4().hex[:8]}.pdf"
    body = b"%PDF-1.4 fake invoice " * 10
    try:
        s3.put_object(Bucket="invoices-inbox", Key=key, Body=body)

        def item():
            return ddb.get_item(TableName="invoices", Key={"file_key": {"S": key}}).get("Item")

        it = wait_for(item, 120, interval=3, what=f"invoices record for {key}")
        size = it.get("size", {})
        check(int(size.get("N", size.get("S", -1))) == len(body), f"size is {size}, expected {len(body)}")
        attrs = client("sqs").get_queue_attributes(QueueUrl=queue_url("invoices-queue"),
                                                   AttributeNames=["RedrivePolicy"])["Attributes"]
        check("RedrivePolicy" in attrs, "invoices-queue has no dead-letter queue (failures retried forever)")
    finally:
        empty_bucket("invoices-inbox")


main(run)
