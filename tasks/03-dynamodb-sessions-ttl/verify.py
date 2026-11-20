import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import time


def run(_):
    ddb = client("dynamodb")
    t = ddb.describe_table(TableName="user-sessions")["Table"]
    keys = {k["KeyType"]: k["AttributeName"] for k in t["KeySchema"]}
    check(keys == {"HASH": "user_id", "RANGE": "session_id"}, f"unexpected key schema {keys}")
    types = {a["AttributeName"]: a["AttributeType"] for a in t["AttributeDefinitions"]}
    check(types.get("user_id") == "S" and types.get("session_id") == "S", "keys must be strings")
    ttl = ddb.describe_time_to_live(TableName="user-sessions")["TimeToLiveDescription"]
    check(ttl.get("TimeToLiveStatus") in ("ENABLED", "ENABLING"), f"TTL not enabled: {ttl}")
    check(ttl.get("AttributeName") == "expires_at", f"TTL attribute is {ttl.get('AttributeName')}")
    exp = str(int(time.time()) + 3600)
    for sid in ("s1", "s2"):
        ddb.put_item(TableName="user-sessions",
                     Item={"user_id": {"S": "verify-user"}, "session_id": {"S": sid}, "expires_at": {"N": exp}})
    items = ddb.query(TableName="user-sessions", KeyConditionExpression="user_id = :u",
                      ExpressionAttributeValues={":u": {"S": "verify-user"}})["Items"]
    check(len(items) == 2, f"expected 2 sessions for one user, got {len(items)}")


main(run)
