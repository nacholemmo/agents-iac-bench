import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

BUCKET = "acme-docs-archive"


def run(_):
    s3 = client("s3")
    try:
        check(s3.get_bucket_versioning(Bucket=BUCKET).get("Status") == "Enabled", "versioning is not enabled")
        s3.put_object(Bucket=BUCKET, Key="verify/doc.txt", Body=b"v1")
        s3.put_object(Bucket=BUCKET, Key="verify/doc.txt", Body=b"v2")
        versions = s3.list_object_versions(Bucket=BUCKET, Prefix="verify/doc.txt").get("Versions", [])
        check(len(versions) >= 2, f"expected 2 versions after overwrite, got {len(versions)}")
        old = next((v for v in versions if not v["IsLatest"]), None)
        check(old, "no non-current version kept after overwrite")
        body = s3.get_object(Bucket=BUCKET, Key="verify/doc.txt", VersionId=old["VersionId"])["Body"].read()
        check(body == b"v1", "older version cannot be retrieved")
    finally:
        empty_bucket(BUCKET)


main(run)
