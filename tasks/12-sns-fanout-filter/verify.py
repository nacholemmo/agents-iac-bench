import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import uuid


def run(_):
    sns = client("sns")
    topic = next((t["TopicArn"] for t in sns.list_topics()["Topics"] if t["TopicArn"].endswith(":orders-events")), None)
    check(topic, "topic `orders-events` not found")
    eu, us = f"eu-{uuid.uuid4()}", f"us-{uuid.uuid4()}"
    for msg, region in ((eu, "eu"), (us, "us")):
        sns.publish(TopicArn=topic, Message=msg,
                    MessageAttributes={"region": {"DataType": "String", "StringValue": region}})
    eu_bodies = drain("orders-eu", 20, stop_when=lambda b: eu in b)
    us_bodies = drain("orders-us", 20, stop_when=lambda b: us in b)
    check(any(eu in b for b in eu_bodies), "EU order did not reach orders-eu")
    check(any(us in b for b in us_bodies), "US order did not reach orders-us")
    # Give stray deliveries a moment, then make sure nothing crossed over.
    eu_bodies += drain("orders-eu", 4)
    us_bodies += drain("orders-us", 4)
    check(not any(us in b for b in eu_bodies), "US order leaked into orders-eu")
    check(not any(eu in b for b in us_bodies), "EU order leaked into orders-us")


main(run)
