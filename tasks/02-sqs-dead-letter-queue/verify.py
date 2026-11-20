import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import time


def run(_):
    sqs = client("sqs")
    main_url, dlq_url = queue_url("orders"), queue_url("orders-dlq")
    sqs.send_message(QueueUrl=main_url, MessageBody="verify-poison")
    receives = 0
    for _ in range(10):
        msgs = sqs.receive_message(QueueUrl=main_url, WaitTimeSeconds=2, VisibilityTimeout=1).get("Messages", [])
        receives += len(msgs)
        if receives >= 3 and not msgs:
            break
        time.sleep(1.5)
    check(receives == 3, f"message was received {receives} times from `orders`, expected exactly 3 before moving")
    bodies = drain("orders-dlq", 15, stop_when=lambda b: b == "verify-poison")
    check("verify-poison" in bodies, "failed message did not land in `orders-dlq`")


main(run)
