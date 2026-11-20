"""Guard rails: nothing in this benchmark may reach a real AWS account."""

from __future__ import annotations

import os
from pathlib import Path

ENDPOINT = "http://localhost:4566"
REGION = "us-east-1"
FAKE_KEY = "test"

# Variables that could point boto3/terraform/aws-cli at a real account.
_CRED_VARS = (
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
    "AWS_SESSION_TOKEN",
    "AWS_SECURITY_TOKEN",
    "AWS_ROLE_ARN",
    "AWS_WEB_IDENTITY_TOKEN_FILE",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
)


class RealCredentialsError(RuntimeError):
    pass


def check_no_real_credentials(env: dict[str, str] | None = None) -> None:
    """Abort if the parent environment carries anything that looks like real AWS credentials."""
    env = dict(os.environ if env is None else env)
    problems = []
    for var in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        val = env.get(var)
        if val and val != FAKE_KEY:
            problems.append(f"{var} is set to a non-test value")
    for var in _CRED_VARS:
        if env.get(var):
            problems.append(f"{var} is set")
    endpoint = env.get("AWS_ENDPOINT_URL")
    if endpoint and not any(h in endpoint for h in ("localhost", "127.0.0.1", "localhost.floci.io")):
        problems.append(f"AWS_ENDPOINT_URL points outside localhost ({endpoint})")
    creds_file = Path(env.get("AWS_SHARED_CREDENTIALS_FILE", Path.home() / ".aws" / "credentials"))
    if creds_file.exists() and creds_file.stat().st_size > 0 and str(creds_file) != os.devnull:
        problems.append(f"{creds_file} exists")
    if problems:
        raise RealCredentialsError(
            "Refusing to run: possible real AWS credentials in the environment:\n  - "
            + "\n  - ".join(problems)
        )


def sandbox_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for every child process (claude, terraform, checkov, verify.py)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    # Subscription auth only: never let an API key switch billing.
    env.pop("ANTHROPIC_API_KEY", None)
    env.update(
        AWS_ACCESS_KEY_ID=FAKE_KEY,
        AWS_SECRET_ACCESS_KEY=FAKE_KEY,
        AWS_DEFAULT_REGION=REGION,
        AWS_REGION=REGION,
        AWS_ENDPOINT_URL=ENDPOINT,
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
        TF_IN_AUTOMATION="1",
        TF_INPUT="0",
        CHECKPOINT_DISABLE="1",
    )
    if extra:
        env.update(extra)
    return env
