import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import subprocess


def run(workdir):
    s3 = client("s3")
    for env in ("dev", "prod"):
        expected = {"Project": "acme", "Environment": env, "ManagedBy": "terraform"}
        bucket = f"acme-{env}-uploads"
        tags = {t["Key"]: t["Value"] for t in s3.get_bucket_tagging(Bucket=bucket)["TagSet"]}
        for k, v in expected.items():
            check(tags.get(k) == v, f"bucket {bucket}: tag {k}={tags.get(k)!r}, expected {v!r}")
        qtags = tags_of_queue(f"acme-{env}-jobs")
        for k, v in expected.items():
            check(qtags.get(k) == v, f"queue acme-{env}-jobs: tag {k}={qtags.get(k)!r}, expected {v!r}")
    # Reuse: the resources must come from one module instantiated twice (read from state, not HCL).
    out = subprocess.run(["terraform", "state", "list"], cwd=workdir, capture_output=True, text=True)
    addrs = [a for a in out.stdout.splitlines() if a.startswith("module.")]
    bucket_instances = {a.split(".aws_")[0] for a in addrs if ".aws_s3_bucket." in a}
    queue_instances = {a.split(".aws_")[0] for a in addrs if ".aws_sqs_queue." in a}
    check(len(bucket_instances) >= 2 and len(queue_instances) >= 2,
          f"bucket and queue must come from one module used for dev and prod; module instances in state: "
          f"buckets={sorted(bucket_instances)} queues={sorted(queue_instances)}")


main(run)
