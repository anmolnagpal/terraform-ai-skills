# Terraform AI Skills

Make the same change across many Terraform module repos: a dry run first, then one pull request per repo.

[![Validate](https://github.com/anmolnagpal/terraform-ai-skills/actions/workflows/validate.yml/badge.svg)](https://github.com/anmolnagpal/terraform-ai-skills/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A skill for Claude Code and other AI coding assistants. The script also works on its own.

```text
$ python3 scripts/bulk.py upgrade --config config/aws.config --dir ~/modules --version 5.99.0
hashicorp/aws target: 5.99.0
DRY RUN: nothing will be pushed, opened or released
terraform-aws-s3: would open a pull request: 5.80.0 to 5.99.0 in versions.tf
terraform-aws-vpc: nothing to change
2 repos, 0 failed
```

## What it does

| Command | Result with `--apply` |
|---|---|
| `list` | Shows the repos that match your settings. Has no `--apply`. |
| `upgrade` | Raises the minimum provider version and opens one pull request per repo |
| `release` | Publishes a release of what is already merged, versioned from the commit messages |

It works with AWS, Google Cloud, Azure and DigitalOcean modules. Any other provider works if you add a settings file.

## Safety

- **Nothing changes without `--apply`**, and `--apply` needs either `--repo NAME` or `--all`.
- **It never pushes to a default branch.** You review and merge every pull request.
- **Your checkouts are not touched.** It works in a temporary copy of the remote default branch.
- **A repo that the change breaks is not pushed.** `terraform validate` must pass. The other repos carry on.
- **Major versions are skipped** unless you pass `--allow-major`.
- **It refuses repos outside your organization.**

It does not run `terraform plan`, so review each pull request as you would any upgrade.

## Install

In Claude Code:

```text
/plugin marketplace add anmolnagpal/terraform-ai-skills
/plugin install terraform-ai-skills@terraform-ai-skills
```

Or clone the repo and run the script. You need Git and Python 3.9 or later. `--apply` also needs [Terraform](https://developer.hashicorp.com/terraform/install) for upgrades, and the [GitHub CLI](https://cli.github.com/).

## Set it up for your repos

Copy a file from `config/` and edit it:

```bash
ORG_NAME="your-org"
PROVIDER_SOURCE="hashicorp/aws"
REPO_PATTERN="terraform-aws-*"
EXCLUDE_REPOS="terraform-aws-template"
```

Clone your module repos side by side in one folder, then try one repo before the rest:

```bash
python3 scripts/bulk.py upgrade --config my.config --dir ~/modules
python3 scripts/bulk.py upgrade --config my.config --dir ~/modules --repo terraform-aws-vpc --apply
```

To undo a change, see [references/safety.md](references/safety.md).

## Related

[devops-skills](https://github.com/anmolnagpal/devops-skills) reviews and writes the Terraform itself, along with Kubernetes, CI pipelines and more. Use it for a single repo, and this one for many.

## License

[MIT](LICENSE)
