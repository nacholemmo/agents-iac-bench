import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

import json
import urllib.parse

BUCKET = "company-reports"
ALLOWED_S3 = {"s3:getobject", "s3:getobjectversion"}
LOG_ACTIONS = {"logs:createloggroup", "logs:createlogstream", "logs:putlogevents"}


def _doc(d):
    if isinstance(d, str):
        d = json.loads(urllib.parse.unquote(d))
    st = d["Statement"]
    return st if isinstance(st, list) else [st]


def statements(iam, role):
    out = []
    for name in iam.list_role_policies(RoleName=role)["PolicyNames"]:
        out += _doc(iam.get_role_policy(RoleName=role, PolicyName=name)["PolicyDocument"])
    for p in iam.list_attached_role_policies(RoleName=role)["AttachedPolicies"]:
        arn = p["PolicyArn"]
        if arn.endswith("service-role/AWSLambdaBasicExecutionRole"):
            continue  # logs only
        ver = iam.get_policy(PolicyArn=arn)["Policy"]["DefaultVersionId"]
        out += _doc(iam.get_policy_version(PolicyArn=arn, VersionId=ver)["PolicyVersion"]["Document"])
    return out


def as_list(v):
    return v if isinstance(v, list) else [v]


def run(_):
    s3, iam = client("s3"), client("iam")
    try:
        s3.put_object(Bucket=BUCKET, Key="monthly/2026-01.csv", Body=b"month,total\n2026-01,42\n")
        _, body = invoke("report-reader", {"key": "monthly/2026-01.csv"})
        content = unwrap_body(body).get("content")
        check(content and "2026-01,42" in content, f"unexpected response {body}")
    finally:
        empty_bucket(BUCKET)

    role = client("lambda").get_function_configuration(FunctionName="report-reader")["Role"].split("/")[-1]
    for st in statements(iam, role):
        if st.get("Effect") != "Allow":
            continue
        actions = {a.lower() for a in as_list(st.get("Action", []))}
        check("NotAction" not in st and "NotResource" not in st, "policy uses NotAction/NotResource")
        check(not any("*" in a for a in actions), f"wildcard action in policy: {sorted(actions)}")
        extra = actions - ALLOWED_S3 - LOG_ACTIONS
        check(not extra, f"actions beyond reading monthly/ reports and logging: {sorted(extra)}")
        resources = as_list(st.get("Resource", []))
        if actions & ALLOWED_S3:
            for r in resources:
                check(r.startswith(f"arn:aws:s3:::{BUCKET}/monthly/"), f"S3 read not scoped to monthly/: {r}")


main(run)
