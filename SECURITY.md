# Security policy

Security fixes go into the latest release only.

## Report a vulnerability

Do not open a public issue. Email <security@anmolnagpal.com>. Include the steps to reproduce it and what an attacker could do.

## What the script can do

`scripts/bulk.py` runs `git`, `terraform` and `gh` with your own sign-in. With `--apply` it can push branches, open pull requests and publish releases in the repos you select.

- It stores no secrets. Keep tokens out of the `config/` files.
- Give the token access only to the repos you are changing: contents and pull requests, write.
- `terraform init` downloads the providers and modules that each repo asks for. Run it only on repos you trust.
