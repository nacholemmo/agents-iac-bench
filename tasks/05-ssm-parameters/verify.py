import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

EXPECTED = {"/myapp/prod/db_host": "db.internal", "/myapp/prod/db_port": "5432", "/myapp/prod/log_level": "info"}


def run(_):
    ssm = client("ssm")
    params = ssm.get_parameters_by_path(Path="/myapp/prod/", Recursive=True, WithDecryption=True)["Parameters"]
    got = {p["Name"]: p["Value"] for p in params}
    for name, value in EXPECTED.items():
        check(got.get(name) == value, f"{name} = {got.get(name)!r}, expected {value!r}")


main(run)
