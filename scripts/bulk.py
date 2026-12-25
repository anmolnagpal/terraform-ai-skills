#!/usr/bin/env python3
"""Change many Terraform module repos at once, one pull request per repo.

Every command only prints what it would do. Nothing is pushed, opened or
released without --apply. Work happens in a temporary git worktree taken from
the remote default branch, so your own checkouts and branches are not touched.

  bulk.py list    --config config/aws.config
  bulk.py upgrade --config config/aws.config
  bulk.py upgrade --config config/aws.config --repo terraform-aws-vpc --apply
  bulk.py release --config config/aws.config
"""
import argparse
import contextlib
import fnmatch
import json
import os
import pathlib
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import urllib.request

REQUIRED = ("ORG_NAME", "PROVIDER_SOURCE", "REPO_PATTERN")


class Problem(Exception):
    """Something that stops work on one repo, or the run if raised before the loop."""


def load_config(path):
    """Read KEY="value" lines. The file is parsed, never executed."""
    config = {}
    for number, line in enumerate(pathlib.Path(path).read_text().splitlines(), 1):
        parts = shlex.split(line, comments=True)
        if not parts:
            continue
        match = re.fullmatch(r"([A-Z_]+)=(.*)", parts[0], re.S)
        if len(parts) != 1 or not match:
            raise Problem(f'{path}:{number}: expected KEY="value"')
        config[match[1]] = match[2]
    missing = [key for key in REQUIRED if not config.get(key)]
    if missing:
        raise Problem(f"{path}: missing {', '.join(missing)}")
    if not re.fullmatch(r"[\w-]+/[\w-]+", config["PROVIDER_SOURCE"]):
        raise Problem(f"{path}: PROVIDER_SOURCE must look like hashicorp/aws")
    return config


def run(*cmd, cwd=None):
    try:
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise Problem(f"{cmd[0]} is not installed") from None
    if done.returncode:
        detail = (done.stderr or done.stdout).strip()[-600:]
        raise Problem(f"{' '.join(cmd[:3])} failed: {detail}")
    return done.stdout.strip()


def parse_version(text):
    match = re.fullmatch(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", text.strip())
    return tuple(int(part or 0) for part in match.groups()) if match else None


def latest_provider(source):
    url = f"https://registry.terraform.io/v1/providers/{source}"
    try:
        with urllib.request.urlopen(url, timeout=20) as reply:
            version = json.load(reply)["version"]
    except (OSError, ValueError, KeyError) as error:
        raise Problem(f"could not look up {source}: {error}. Pass --version instead") from None
    if not parse_version(version):
        raise Problem(f"latest {source} is {version}, not a stable release. Pass --version instead")
    return version


def find_repos(root, config, only):
    skip = set(config.get("EXCLUDE_REPOS", "").split())
    found = sorted(p.name for p in root.iterdir() if (p / ".git").exists()
                   and fnmatch.fnmatchcase(p.name, config["REPO_PATTERN"]) and p.name not in skip)
    unknown = set(only or ()) - set(found)
    if unknown:
        raise Problem(f"not found, excluded, or not matching REPO_PATTERN: {', '.join(sorted(unknown))}")
    return [name for name in found if not only or name in only]


def remote_base(repo, config):
    """Check the remote belongs to the configured organization, then fetch it."""
    url = run("git", "remote", "get-url", "origin", cwd=repo)
    slug = f"{config['ORG_NAME']}/{repo.name}"
    if not re.search(rf"[:/]{re.escape(slug)}(\.git)?/?$", url, re.I):
        raise Problem(f"origin is {url}, not {slug}")
    head = run("git", "ls-remote", "--symref", "origin", "HEAD", cwd=repo)
    match = re.match(r"ref: refs/heads/(\S+)\s+HEAD", head)
    if not match:
        raise Problem("could not read the remote default branch")
    run("git", "fetch", "--quiet", "--tags", "origin", match[1], cwd=repo)
    return slug, match[1], run("git", "rev-parse", "FETCH_HEAD", cwd=repo)


@contextlib.contextmanager
def worktree(repo, sha):
    with tempfile.TemporaryDirectory(prefix="tf-bulk-") as temp:
        path = pathlib.Path(temp) / repo.name
        run("git", "worktree", "add", "--quiet", "--detach", str(path), sha, cwd=repo)
        try:
            yield path
        finally:
            run("git", "worktree", "remove", "--force", str(path), cwd=repo)


def block_end(text, start):
    depth = 0
    for index in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return index + 1
    raise Problem("unbalanced braces in required_providers")


def raise_minimum(text, source, target):
    """Raise the ">=" minimum of one provider. Returns the new text, old minimums and constraints left alone."""
    old, manual, edits = [], [], []
    for block in re.finditer(r"\brequired_providers\s*\{", text):
        end = block_end(text, block.end() - 1)
        for entry in re.finditer(r"[\w-]+\s*=\s*\{", text[block.end():end]):
            start = block.end() + entry.end() - 1
            body = text[start:block_end(text, start)]
            if not re.search(rf'\bsource\s*=\s*"(registry\.terraform\.io/)?{re.escape(source)}"', body, re.I):
                continue
            version = re.search(r'\bversion\s*=\s*"([^"]*)"', body)
            simple = version and re.fullmatch(r"\s*>=\s*([\d.]+)\s*", version[1])
            current = simple and parse_version(simple[1])
            if not current:
                manual.append(version[1] if version else "no version")
            elif current < parse_version(target):
                old.append(simple[1])
                edits.append((start + version.start(1), start + version.end(1)))
    for start, end in reversed(edits):
        text = f"{text[:start]}>= {target}{text[end:]}"
    return text, old, manual


def validate(tree, folder):
    try:
        run("terraform", "init", "-backend=false", "-input=false", "-no-color", cwd=folder)
        run("terraform", "validate", "-no-color", cwd=folder)
    except Problem as error:
        raise Problem(f"in folder {folder.relative_to(tree)}: {error}") from None


def write(tree, files):
    for name, text in files.items():
        with (tree / name).open("w", newline="") as file:
            file.write(text)


def check(tree, before, after):
    """Validate each changed folder. Returns subfolders that already failed before the change."""
    broken = []
    for folder in sorted({tree} | {(tree / name).parent for name in after}):
        try:
            validate(tree, folder)
        except Problem:
            if folder == tree:
                raise
            write(tree, before)
            try:
                validate(tree, folder)
            except Problem:
                broken.append(str(folder.relative_to(tree)))
            else:
                raise
            finally:
                write(tree, after)
    return broken


def upgrade(repo, config, args):
    slug, base, sha = remote_base(repo, config)
    source, target = config["PROVIDER_SOURCE"], args.version
    branch = f"chore/{source.split('/')[1]}-provider-{target}"
    if run("git", "ls-remote", "--heads", "origin", branch, cwd=repo):
        return f"skipped: branch {branch} already exists on the remote"
    with worktree(repo, sha) as tree:
        originals, changed, old, manual = {}, {}, [], []
        for name in run("git", "ls-files", "*.tf", cwd=tree).splitlines():
            path = tree / name
            if path.is_symlink():
                continue
            with path.open(newline="") as file:
                text = file.read()
            new, before, left = raise_minimum(text, source, target)
            manual += [f"{name} ({constraint})" for constraint in left]
            if new != text:
                originals[name], changed[name] = text, new
                old += before
        note = f". Left alone, check by hand: {', '.join(manual)}" if manual else ""
        if not changed:
            return f"nothing to change{note}"
        lowest = min(old, key=parse_version)
        if parse_version(lowest)[0] < parse_version(target)[0] and not args.allow_major:
            return (f"skipped: {lowest} to {target} crosses a major version. Read the provider's upgrade guide, "
                    f"then use --allow-major, or --version to stay on {parse_version(lowest)[0]}.x")
        write(tree, changed)
        broken = check(tree, originals, changed) if args.validate or args.apply else []
        if broken:
            note += f". Already failed validation before this change: {', '.join(broken)}"
        summary = f"{lowest} to {target} in {', '.join(changed)}{note}"
        if not args.apply:
            return f"would open a pull request: {summary}"
        title = f"chore: raise minimum {source} provider to {target}"
        run("git", "add", "--", *changed, cwd=tree)
        run("git", "commit", "--quiet", "-m", title, cwd=tree)
        run("git", "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}", cwd=tree)
        body = f"Raises the minimum `{source}` version from {lowest} to {target}.\n\nChanged files:\n"
        body += "".join(f"- `{name}`\n" for name in changed)
        body += "\n`terraform init` and `terraform validate` passed for each changed folder"
        body += f", except {', '.join(f'`{name}`' for name in broken)}, which already failed before this change" if broken else ""
        body += ". No plan was run.\n"
        if manual:
            body += "\nNot changed, please check by hand:\n" + "".join(f"- {item}\n" for item in manual)
        try:
            link = run("gh", "pr", "create", "--repo", slug, "--base", base, "--head", branch,
                       "--title", title, "--body", body, cwd=tree)
        except Problem as error:
            raise Problem(f"branch {branch} was pushed, but no pull request was opened: {error}") from None
        return f"opened {link}: {summary}"


def next_version(tag, log):
    """Pick the next version from conventional commits. Returns the new tag and the size of the bump."""
    prefix, (major, minor, patch) = tag[:1] if tag.startswith("v") else "", parse_version(tag)
    subjects = [entry.strip().split("\n")[0] for entry in log]
    if any(re.match(r"\w+(\([^)]*\))?!:", s) for s in subjects) or any(
            re.search(r"^BREAKING[ -]CHANGE:", entry, re.M) for entry in log):
        return f"{prefix}{major + 1}.0.0", "major"
    if any(re.match(r"feat(\([^)]*\))?:", s) for s in subjects):
        return f"{prefix}{major}.{minor + 1}.0", "minor"
    return f"{prefix}{major}.{minor}.{patch + 1}", "patch"


def release(repo, config, args):
    slug, _, sha = remote_base(repo, config)
    tags = [tag for tag in run("git", "tag", "--merged", sha, cwd=repo).splitlines() if parse_version(tag)]
    if not tags:
        return "skipped: no earlier version tag. Create the first release by hand"
    last = max(tags, key=parse_version)
    log = [entry for entry in run("git", "log", "--format=%B%x00", f"{last}..{sha}", cwd=repo).split("\0") if entry.strip()]
    if not log:
        return f"nothing new since {last}"
    tag, size = next_version(last, log)
    summary = f"{last} to {tag} ({size}, {len(log)} commits) at {sha[:7]}"
    if size == "major" and not args.allow_major:
        return f"skipped: {summary}. Breaking change, use --allow-major"
    if not args.apply:
        return f"would release {summary}"
    link = run("gh", "release", "create", tag, "--repo", slug, "--target", sha, "--title", tag, "--generate-notes", cwd=repo)
    return f"released {summary}: {link}"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("list", "show the repos that match"), ("upgrade", "raise the minimum provider version"),
                       ("release", "release what is already merged")):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("--config", required=True)
        command.add_argument("--dir", default=".", type=pathlib.Path, help="folder that holds the cloned repos")
        command.add_argument("--repo", action="append", help="only this repo (repeatable)")
        if name != "list":
            command.add_argument("--all", action="store_true", help="needed with --apply when no --repo is given")
            command.add_argument("--apply", action="store_true", help="make the change. Without it, only print")
            command.add_argument("--allow-major", action="store_true")
        if name == "upgrade":
            command.add_argument("--version", help="target version (default: latest in the Terraform Registry)")
            command.add_argument("--validate", action="store_true", help="also run terraform validate in a dry run")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        repos = find_repos(args.dir, config, args.repo)
        if args.command == "list":
            print("\n".join(repos) or "no matching repos")
            return 0
        if args.apply and not (args.repo or args.all):
            raise Problem(f"--apply needs --repo NAME, or --all to change all {len(repos)} repos")
        if args.command == "upgrade":
            args.version = args.version or latest_provider(config["PROVIDER_SOURCE"])
            if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
                raise Problem("--version must look like 6.1.0")
            print(f"{config['PROVIDER_SOURCE']} target: {args.version}")
    except (Problem, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print("APPLYING CHANGES" if args.apply else "DRY RUN: nothing will be pushed, opened or released")
    with tempfile.TemporaryDirectory(prefix="tf-bulk-cache-") as cache:
        # Download each provider once per run, not once per folder
        os.environ.setdefault("TF_PLUGIN_CACHE_DIR", cache)
        return process(repos, config, args)


def process(repos, config, args):
    failed = 0
    for name in repos:
        try:
            result = {"upgrade": upgrade, "release": release}[args.command]((args.dir / name).resolve(), config, args)
        except (Problem, OSError, UnicodeError) as error:
            failed += 1
            result = f"FAILED: {error}"
        print(f"{name}: {result}", flush=True)
    print(f"{len(repos)} repos, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    # Let "finally" blocks remove temporary worktrees when the run is stopped
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    sys.exit(main())
