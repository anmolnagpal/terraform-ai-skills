"""Run with: python3 -m unittest discover -s tests. Uses local git remotes and stand-ins for gh and terraform."""
import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import bulk  # noqa: E402

TF = '''terraform {
  required_version = ">= 1.10.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.80.0"
    }
    random = {
      source  = "hashicorp/random"
      version = ">= 3.1.0"
    }
  }
}
'''


class Pure(unittest.TestCase):
    def test_only_the_chosen_provider_changes(self):
        new, old, manual = bulk.raise_minimum(TF, "hashicorp/aws", "5.99.0")
        self.assertEqual(new, TF.replace("5.80.0", "5.99.0"))
        self.assertEqual((old, manual), (["5.80.0"], []))

    def test_never_lowers_a_version(self):
        self.assertEqual(bulk.raise_minimum(TF, "hashicorp/aws", "5.9.0")[0], TF)

    def test_other_constraints_are_reported_not_changed(self):
        for constraint in ("~> 5.80", ">= 5.0, < 6.0", "5.80.0"):
            text = TF.replace(">= 5.80.0", constraint)
            self.assertEqual(bulk.raise_minimum(text, "hashicorp/aws", "5.99.0"), (text, [], [constraint]))

    def test_next_version(self):
        for tag, log, want in (("v1.2.3", ["fix: a"], ("v1.2.4", "patch")), ("1.2.3", ["feat(x): a", "fix: b"], ("1.3.0", "minor")),
                               ("1.2.3", ["feat!: a"], ("2.0.0", "major")), ("1.2.3", ["fix: a\n\nBREAKING CHANGE: b"], ("2.0.0", "major"))):
            self.assertEqual(bulk.next_version(tag, log), want)

    def test_configs(self):
        for path in sorted((ROOT / "config").glob("*.config")):
            bulk.load_config(path)

    def test_config_is_not_executed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "x.config"
            path.write_text(f'ORG_NAME="$(touch {temp}/ran)"\nPROVIDER_SOURCE="hashicorp/aws"\nREPO_PATTERN="x"\n')
            bulk.load_config(path)
            self.assertFalse((pathlib.Path(temp) / "ran").exists())


class EndToEnd(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = pathlib.Path(temp.name)
        self.work, self.calls = self.temp / "work", self.temp / "calls"
        self.work.mkdir()
        self.calls.touch()
        tools = self.temp / "bin"
        tools.mkdir()
        for name, extra in (("gh", "echo https://example.test/1"), ("terraform", '[ ! -f fail-validate ] && ! { [ -f fail-new ] && grep -q 5.99.0 versions.tf; } || { echo broken >&2; exit 1; }')):
            (tools / name).write_text(f'#!/bin/sh\necho "{name} $1 $2 $3" >> "{self.calls}"\n{extra}\n')
            (tools / name).chmod(0o755)
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ.update(PATH=f"{tools}:{os.environ['PATH']}", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                          **{f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "t"), ("EMAIL", "t@example.test"))})
        self.config = self.temp / "aws.config"
        self.config.write_text('ORG_NAME="acme"\nPROVIDER_SOURCE="hashicorp/aws"\nREPO_PATTERN="terraform-aws-*"\nEXCLUDE_REPOS="terraform-aws-template"\n')
        for name in ("a", "b", "template"):
            self.repo(f"terraform-aws-{name}")

    def git(self, *args, cwd):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def repo(self, name, org="acme"):
        remote, path = self.temp / org / f"{name}.git", self.work / name
        self.git("init", "-q", "--bare", "-b", "trunk", str(remote), cwd=self.temp)
        self.git("init", "-q", "-b", "trunk", str(path), cwd=self.temp)
        (path / "versions.tf").write_text(TF)
        (path / "examples/basic").mkdir(parents=True)
        (path / "examples/basic/versions.tf").write_text(TF)
        self.git("add", ".", cwd=path)
        self.git("commit", "-qm", "feat: first", cwd=path)
        self.git("tag", "1.0.0", cwd=path)
        self.git("remote", "add", "origin", str(remote), cwd=path)
        self.git("push", "-q", "--tags", "origin", "trunk", cwd=path)

    def commit(self, name, message, file="notes"):
        path = self.work / name
        (path / file).write_text(message)
        self.git("add", file, cwd=path)
        self.git("commit", "-qm", message, cwd=path)
        self.git("push", "-q", "origin", "trunk", cwd=path)

    def bulk(self, command, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = bulk.main([command, "--config", str(self.config), "--dir", str(self.work), *args])
        return code, out.getvalue()

    def refs(self):
        return {p.name: self.git("for-each-ref", cwd=p) for p in (self.temp / "acme").iterdir()}

    def test_dry_run_changes_nothing(self):
        self.commit("terraform-aws-a", "fix: x")
        before = self.refs()
        code, out = self.bulk("upgrade", "--version", "5.99.0")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("would open a pull request"), 2, out)
        self.assertNotIn("template", out)
        self.assertIn("would release 1.0.0 to 1.0.1", self.bulk("release")[1])
        self.assertEqual(self.refs(), before)
        self.assertEqual(self.calls.read_text(), "")

    def test_apply_opens_one_pr_and_leaves_the_checkout_alone(self):
        path = self.work / "terraform-aws-a"
        (path / "versions.tf").write_text("unfinished work")
        (path / "secret.txt").write_text("untracked")
        code, out = self.bulk("upgrade", "--version", "5.99.0", "--repo", "terraform-aws-a", "--apply")
        self.assertEqual(code, 0, out)
        remote = self.temp / "acme/terraform-aws-a.git"
        files = self.git("diff", "--name-only", "trunk", "chore/aws-provider-5.99.0", cwd=remote)
        self.assertEqual(files.split(), ["examples/basic/versions.tf", "versions.tf"])
        self.assertEqual(self.git("log", "-1", "--format=%s", "trunk", cwd=remote), "feat: first")
        self.assertEqual((path / "versions.tf").read_text(), "unfinished work")
        self.assertEqual(self.git("branch", "--format=%(refname:short)", cwd=path), "trunk")
        self.assertEqual(len(self.git("worktree", "list", cwd=path).splitlines()), 1)
        self.assertEqual(self.calls.read_text().count("gh pr create"), 1)
        self.assertNotIn("chore/", self.git("for-each-ref", cwd=self.temp / "acme/terraform-aws-b.git"))
        self.assertIn("already exists", self.bulk("upgrade", "--version", "5.99.0", "--repo", "terraform-aws-a", "--apply")[1])

    def test_apply_needs_a_target(self):
        before = self.refs()
        for command in (("upgrade", "--version", "5.99.0"), ("release",)):
            code, out = self.bulk(*command, "--apply")
            self.assertEqual(code, 2)
            self.assertIn("--all", out)
        self.assertEqual(self.refs(), before)

    def test_major_versions_need_a_flag(self):
        self.assertEqual(self.bulk("upgrade", "--version", "6.0.0")[1].count("crosses a major"), 2)
        self.assertEqual(self.bulk("upgrade", "--version", "6.0.0", "--allow-major")[1].count("would open"), 2)

    def test_failed_validation_stops_that_repo_only(self):
        self.commit("terraform-aws-a", "fix: x", "fail-validate")
        code, out = self.bulk("upgrade", "--version", "5.99.0", "--all", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("terraform-aws-a: FAILED: in folder .:", out)
        self.assertIn("terraform-aws-b: opened", out)
        self.assertNotIn("chore/", self.refs()["terraform-aws-a.git"])

    def test_folder_that_was_already_broken_is_noted(self):
        self.commit("terraform-aws-a", "fix: x", "examples/basic/fail-validate")
        code, out = self.bulk("upgrade", "--version", "5.99.0", "--repo", "terraform-aws-a", "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("Already failed validation before this change: examples/basic", out)
        show = self.git("show", "chore/aws-provider-5.99.0:examples/basic/versions.tf", cwd=self.temp / "acme/terraform-aws-a.git")
        self.assertIn(">= 5.99.0", show)

    def test_folder_broken_by_the_change_stops_the_repo(self):
        self.commit("terraform-aws-a", "fix: x", "examples/basic/fail-new")
        code, out = self.bulk("upgrade", "--version", "5.99.0", "--repo", "terraform-aws-a", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("FAILED: in folder examples/basic", out)
        self.assertNotIn("chore/", self.refs()["terraform-aws-a.git"])

    def test_stopping_a_run_removes_the_worktree(self):
        started = self.temp / "started"
        (self.temp / "bin/terraform").write_text(f"#!/bin/sh\ntouch {started}\nexec sleep 30\n")
        process = subprocess.Popen([sys.executable, str(ROOT / "scripts/bulk.py"), "upgrade", "--config", str(self.config), "--dir", str(self.work),
                                    "--version", "5.99.0", "--validate"], stdout=subprocess.DEVNULL)
        for _ in range(200):
            if started.exists():
                break
            time.sleep(0.05)
        process.terminate()
        self.assertEqual(process.wait(timeout=20), 143)
        self.assertEqual(len(self.git("worktree", "list", cwd=self.work / "terraform-aws-a").splitlines()), 1)

    def test_wrong_organization_is_refused(self):
        self.repo("terraform-aws-fork", org="someone")
        code, out = self.bulk("upgrade", "--version", "5.99.0", "--repo", "terraform-aws-fork", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("not acme/terraform-aws-fork", out)

    def test_release_uses_merged_commits_and_never_pushes(self):
        self.commit("terraform-aws-a", "feat: more")
        before = self.refs()
        code, out = self.bulk("release", "--all", "--apply")
        self.assertEqual(code, 0, out)
        self.assertIn("released 1.0.0 to 1.1.0", out)
        self.assertIn("terraform-aws-b: nothing new since 1.0.0", out)
        self.assertEqual(self.calls.read_text(), "gh release create 1.1.0\n")
        self.assertEqual(self.refs(), before)


if __name__ == "__main__":
    unittest.main()
