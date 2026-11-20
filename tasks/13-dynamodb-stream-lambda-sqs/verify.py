import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import uuid


def run(_):
    ddb = client("dynamodb")
    cid = f"verify-{uuid.uuid4().hex[:10]}"
    ddb.put_item(TableName="customers", Item={"customer_id": {"S": cid}, "name": {"S": "Ada"}})
    bodies = drain("welcome-emails", 90, stop_when=lambda b: cid in b)
    check(any(cid in b for b in bodies), "no welcome message for the new customer")
    ddb.update_item(TableName="customers", Key={"customer_id": {"S": cid}},
                    UpdateExpression="SET #n = :n", ExpressionAttributeNames={"#n": "name"},
                    ExpressionAttributeValues={":n": {"S": "Ada L."}})
    again = drain("welcome-emails", 20)
    check(not any(cid in b for b in again), "an update to an existing customer sent another welcome message")


main(run)
