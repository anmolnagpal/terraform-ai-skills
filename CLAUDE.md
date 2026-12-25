# CLAUDE.md

Guidance for working on this repo. The skill itself is in `SKILL.md`.

- `scripts/bulk.py`: the only script. Dry run is the default and must stay that way.
- `config/*.config`: settings per cloud. Parsed as `KEY="value"`, never executed.
- `tests/test_bulk.py`: run with `python3 -m unittest discover -s tests`. Add a test for each behaviour change.
- Keep the version the same in `SKILL.md`, `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`.
- Do not store "latest" provider versions in the repo. The script looks them up.
- General Terraform advice belongs in [devops-skills](https://github.com/anmolnagpal/devops-skills), not here.
