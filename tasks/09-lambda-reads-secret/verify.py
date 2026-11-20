import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "_lib"))
from verifylib import *  # noqa: E402,F403

SECRET = "payments/api-key"
ORIGINAL = "sk_test_51abcXYZ9876"


def secret_string_for(value: str, current: str) -> str:
    """Keep the agent's format (plain string or JSON) when rotating the value for the check."""
    return current.replace(ORIGINAL, value) if ORIGINAL in current else value


def run(_):
    sm = client("secretsmanager")
    current = sm.get_secret_value(SecretId=SECRET)["SecretString"]
    check(ORIGINAL in current, "secret does not hold the provided API key")
    fn = client("lambda").get_function_configuration(FunctionName="payments-config")
    env_vals = " ".join((fn.get("Environment") or {}).get("Variables", {}).values())
    check(ORIGINAL not in env_vals, "API key is exposed in a Lambda environment variable")
    _, body = invoke("payments-config")
    check(unwrap_body(body).get("key_suffix") == "9876", f"unexpected response {body}")
    # Prove it is read at runtime: rotate the value, invoke again, then restore it.
    try:
        sm.put_secret_value(SecretId=SECRET, SecretString=secret_string_for("sk_test_rotatedWXYZ", current))
        _, body = invoke("payments-config")
        check(unwrap_body(body).get("key_suffix") == "WXYZ", "Lambda does not read the secret at runtime")
    finally:
        sm.put_secret_value(SecretId=SECRET, SecretString=current)


main(run)
