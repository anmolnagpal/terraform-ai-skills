# Undoing a bulk change

## A pull request that is not merged

```bash
gh pr close NUMBER --repo ORG/REPO --delete-branch
```

## A pull request that is merged

Use the **Revert** button on the pull request. It opens a new pull request, so the change is reviewed. Do not force push or reset the default branch.

## A release

Do not delete or move a tag that people may already use. Fix the problem and publish a new patch release, then add a note to the bad release:

```bash
gh release edit TAG --repo ORG/REPO --notes "Do not use. Fixed in NEXT_TAG."
```

## Limiting what a run can touch

- List repos that must never change in `EXCLUDE_REPOS`.
- Use a token that can only reach the repos you are changing, and protect their default branches.
- The script refuses a repo whose `origin` is not `ORG_NAME/<folder name>`.
