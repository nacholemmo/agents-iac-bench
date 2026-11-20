import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import uuid


def run(_):
    page = f"/verify-{uuid.uuid4()}"
    invoke("record-visit", {"page": page})
    invoke("record-visit", {"page": page})
    ddb = client("dynamodb")
    t = ddb.describe_table(TableName="visits")["Table"]
    check(t["KeySchema"][0]["AttributeName"] == "visit_id", "table key is not visit_id")

    def found():
        items = ddb.scan(TableName="visits", FilterExpression="page = :p",
                         ExpressionAttributeValues={":p": {"S": page}})["Items"]
        return items if len(items) >= 2 else None

    items = wait_for(found, 20, what="2 visit records with the invoked page")
    check(items[0]["visit_id"] != items[1]["visit_id"], "visit_id is not unique per call")
    check(len(items[0]) >= 3, "record should hold visit_id, page and a timestamp")


main(run)
