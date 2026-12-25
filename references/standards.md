# Module Standards Reference

These are CloudDrove's standards, based on terraform-aws-modules. Agree with the user which of them apply to their repos.

## Required Files (Every Module)

| File | Purpose |
|------|---------|
| `main.tf` | Primary resource definitions |
| `variables.tf` | Input variable declarations |
| `outputs.tf` | Output definitions |
| `versions.tf` | Terraform and provider version constraints |
| `README.md` | Documentation (auto-generated from README.yaml) |
| `README.yaml` | Canonical documentation source |
| `CHANGELOG.md` | Semantic version history |
| `LICENSE` | Apache 2.0 |
| `SECURITY.md` | Vulnerability reporting policy |
| `CONTRIBUTING.md` | Development guidelines |
| `.pre-commit-config.yaml` | Pre-commit hooks (antonbabenko/pre-commit-terraform) |
| `.editorconfig` | Code style (2-space indent, UTF-8, LF) |
| `.releaserc.json` | Semantic-release automation |
| `.gitignore` | VCS exclusions |
| `.deepsource.toml` | Code quality analysis |
| `Makefile` | Build/doc generation commands |

## Required Directories

| Directory | Purpose |
|-----------|---------|
| `.github/workflows/` | CI/CD workflows |
| `.github/PULL_REQUEST_TEMPLATE.md` | PR template |
| `.github/CODEOWNERS` | Team ownership |
| `.github/dependabot.yml` | Dependency auto-updates |
| `examples/basic/` | Minimal working example |
| `examples/complete/` | Full-featured example |
| `docs/` | Additional documentation (io.md) |

## versions.tf Format

```hcl
terraform {
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.80.0"
    }
  }
}
```

Rules:

- `required_version` = Terraform core version (always 1.x)
- `version` under `required_providers` = provider version (varies per provider)
- Do not mix up the two values
- Set each minimum to the oldest version the module works with, not the newest release

## Commit Message Format

All repos enforce conventional commits via commitlint.

```
type: description
```

Allowed types: `fix`, `feat`, `docs`, `ci`, `chore`, `test`, `refactor`, `style`, `perf`, `build`, `revert`

NO emojis in commit messages or PR titles.

## Pre-commit Standard

Use the latest release of [pre-commit-terraform](https://github.com/antonbabenko/pre-commit-terraform/releases) with:
- `terraform_fmt`: auto-format
- `terraform_docs`: generate docs
- `terraform_tflint`: 12 specific lint rules
- `terraform_validate`: syntax validation
- Standard hooks: merge-conflict, EOF-fixer, trailing-whitespace

## CI/CD Workflows

Required workflows per module:
1. `tf-checks.yml`: terraform validate/fmt/init (use `provider: none`)
2. `tflint.yml`: linting
3. `trivy.yml` or `checkov.yml`: security scanning
4. `pr_checks.yml`: PR title/commit validation
5. `automerge.yml`: auto-merge
6. `stale_pr.yml`: stale PR management
7. `tag-release.yml`: semantic versioning

For CloudDrove's shared `tf-checks` workflow, set `provider: none` when it only validates, so it needs no cloud sign-in.
Pin shared workflow references to SHA for reproducibility.
