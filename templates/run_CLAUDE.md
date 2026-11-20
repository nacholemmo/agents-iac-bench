# Workspace

## Local cloud (floci)

- "AWS" here means Floci, a local AWS emulator at `http://localhost:4566`. It is already running
  with a clean state. Check it with `floci aws status` if needed; do not stop or restart it.
- The shell environment is already wired to the emulator (`AWS_ENDPOINT_URL`, `test`/`test`
  credentials, `us-east-1`). Run `aws ...` and `terraform ...` directly, without prefixing
  environment variables or `export`.
- Never run anything against a real AWS account. Use only the fake credentials `test`/`test`
  and localhost endpoints.
- `provider.tf` is already configured for the emulator. Keep it as is and keep the Terraform root
  in this directory.
- When you finish, leave the infrastructure deployed (`terraform apply` done).
