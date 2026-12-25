# Contributing

1. Create a branch and make one change per pull request.
2. Run the tests. They use local Git repos and never reach GitHub or a cloud account:

   ```bash
   python3 -m unittest discover -s tests
   ```

3. Use [Conventional Commits](https://www.conventionalcommits.org/) for commit messages.

Keep these true in any change:

- Without `--apply`, nothing is pushed, opened or released.
- Nothing is pushed to a default branch.
- `scripts/bulk.py` uses only the Python standard library.
