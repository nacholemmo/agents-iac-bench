import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import uuid


def run(_):
    sns = client("sns")
    topic = next((t["TopicArn"] for t in sns.list_topics()["Topics"] if t["TopicArn"].endswith(":alerts")), None)
    check(topic, "topic `alerts` not found")
    token = f"verify-{uuid.uuid4()}"
    sns.publish(TopicArn=topic, Message=token)
    bodies = drain("alerts-inbox", 30, stop_when=lambda b: token in b)
    check(any(token in b for b in bodies), "published message did not reach `alerts-inbox`")


main(run)
