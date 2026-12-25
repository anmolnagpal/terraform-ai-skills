---
name: terraform-ai-skills
description: Make the same change across many Terraform module repositories, with a dry run first and one pull request per repo. Use when the user wants to raise a provider version across all their modules, release many modules at once, or bring many module repos to the same standard, on AWS, Google Cloud, Azure or DigitalOcean. Not for a single Terraform project.
version: 0.1.0
metadata:
  openclaw:
    requires:
      bins:
        - git
        - python3
      bins_optional:
        - terraform
        - gh
    os:
      - linux
      - macos
    homepage: https://github.com/anmolnagpal/terraform-ai-skills
    license: MIT
    author: Anmol Nagpal
---

# Terraform bulk module changes

`scripts/bulk.py` in this skill's folder does the work. It **only prints what it would do** unless you pass `--apply`.

## Rules

1. Always run the command without `--apply` first and show the user the output.
2. Use `--apply` only after the user has seen that output and said yes. Ask again for each new command.
3. Apply to one repo first with `--repo NAME`. Move on when its pull request checks pass.
4. Use `--all` only when the user asks for every repo.
5. Never merge the pull requests, push to a default branch, or force push. The user merges.
6. Use `--allow-major` only after reading the provider's upgrade guide and telling the user what breaks.
7. If a repo reports `FAILED`, stop and show the error. Do not work around it.

## Setup

- The module repos are already cloned side by side in one folder.
- Pick the file in `config/` for the user's cloud. `ORG_NAME`, `REPO_PATTERN` and `EXCLUDE_REPOS` must match their repos, so check these with the user. The defaults are for CloudDrove.
- `--apply` needs `terraform`, and `gh` signed in to an account that can push to those repos.

```bash
python3 scripts/bulk.py list --config config/aws.config --dir ~/modules
```

## Raise the provider version

```bash
# Show the changes
python3 scripts/bulk.py upgrade --config config/aws.config --dir ~/modules

# Open one pull request
python3 scripts/bulk.py upgrade --config config/aws.config --dir ~/modules --repo terraform-aws-vpc --apply
```

- The target is the latest version in the Terraform Registry. Use `--version 6.1.0` to choose another.
- Only `>=` constraints are changed. Others, such as `~> 5.80`, are listed for the user to decide.
- A move to a new major version is skipped unless `--allow-major` is given.
- `terraform init` and `terraform validate` must pass in the main module and each changed folder before anything is pushed. A subfolder that already failed before the change is noted in the pull request instead. No plan is run, so say that behaviour changes are not covered.

Before a bulk upgrade, ask why the minimum needs to rise. A minimum of `>= 5.80` already allows newer versions. Raising it forces every user of the module to upgrade, so it is only needed when the module uses something the older version lacks.

## Release modules

```bash
python3 scripts/bulk.py release --config config/aws.config --dir ~/modules
```

- It releases what is already merged on the default branch. It never commits or pushes a branch.
- The next version comes from the commit messages since the last tag: `fix` is a patch, `feat` is a minor, and `!` or `BREAKING CHANGE` is a major, which needs `--allow-major`.
- Check that the default branch passes its checks first. A published module version may already be in use, so treat releases as permanent.

## Bring repos to one standard

There is no script for this. Follow [references/standards.md](references/standards.md): report what is missing in each repo, agree the list with the user, then open one pull request per repo.

## If something goes wrong

See [references/safety.md](references/safety.md).

## Related

To review or write the Terraform itself, use [devops-skills](https://github.com/anmolnagpal/devops-skills).
