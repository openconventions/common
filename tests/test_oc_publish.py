import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import oc_publish  # noqa: E402
import oc_release  # noqa: E402

CHANGELOG = """# Changelog

## [Unreleased]

## [1.0.0] - 2026-05-01

First release, see [the logo][logo].

[logo]: https://example.com/logo
[Unreleased]: https://example.com/compare
[1.0.0]: https://example.com/v1.0.0
"""
# A gh that keeps the releases of its platform in the JSON file $GH_STATE and logs its commands.
GH = """#!{python}
import hashlib, json, os, sys
from pathlib import Path
state = Path(os.environ["GH_STATE"])
data = json.loads(state.read_text()) if state.is_file() else {{"log": [], "release": None}}
args = sys.argv[1:]
data["log"].append(args[1])
data["repo"] = args[args.index("--repo") + 1]
if os.environ.get("GH_FAILS"):
    sys.exit("gh: To get started with GitHub CLI, please run: gh auth login")
def asset(path):
    return {{"name": Path(path).name, "digest": "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()}}
code = 0
if args[1] == "view":
    if data["release"] is None:
        print("release not found", file=sys.stderr)
        code = 1
    else:
        print(json.dumps(data["release"]))
elif args[1] == "create":
    data["release"] = {{"assets": [asset(args[3])], "isDraft": False}}
    data["title"], data["notes"] = args[args.index("--title") + 1], Path(args[args.index("--notes-file") + 1]).read_text()
elif args[1] == "upload":
    kept = [a for a in data["release"]["assets"] if a["name"] != asset(args[3])["name"]]
    if len(kept) < len(data["release"]["assets"]) and "--clobber" not in args:
        sys.exit("asset under the same name already exists")
    data["release"]["assets"] = kept
    data["release"]["assets"].append(asset(args[3]))
elif args[1] == "edit":
    data["release"]["isDraft"] = False
state.write_text(json.dumps(data))
sys.exit(code)
"""
GPG = '#!/bin/sh\ncat >/dev/null\nprintf -- "-----BEGIN PGP SIGNATURE-----\\n\\nx\\n-----END PGP SIGNATURE-----\\n"\necho "[GNUPG:] SIG_CREATED D 1 1 0 0 x" >&2\n'
# An ssh that knows the alias github-work and serves the repositories below $SSH_ROOT.
SSH = """#!/bin/sh
if [ "$1" = -G ]; then echo "user git"; echo "hostname github.com"; exit; fi
for command; do :; done
cd "$SSH_ROOT" && eval "git ${command#git-}"
"""


class NotesTest(unittest.TestCase):
    def test_the_section_without_date_and_version_links(self):
        self.assertEqual(oc_publish.notes_of(CHANGELOG, "1.0.0"),
                         "First release, see [the logo][logo].\n\n[logo]: https://example.com/logo")
        self.assertEqual(oc_publish.notes_of("## [1.0.0]\n- one\n", "1.0.0"), "- one")
        self.assertIsNone(oc_publish.notes_of("## [1.0.0] - 2026-05-01\n\n## [0.9.0]\n- x\n", "1.0.0"))
        self.assertIsNone(oc_publish.notes_of(CHANGELOG, "1.1.0"))

    def test_links_defined_at_the_end_of_the_file_come_along(self):
        text = ("## [1.1.0](https://example.com/v1.1.0) (2026-05-01)\n\n- see [Docs] and [text][api]\n\n"
                "```\n## no heading\n```\n\n## [1.0.0]\n- y\n\n[docs]: https://example.com/docs\n"
                "[api]: https://example.com/api\n[other]: https://example.com/other\n[1.1.0]: https://example.com/v1.1.0\n")
        self.assertEqual(oc_publish.notes_of(text, "1.1.0"),
                         "- see [Docs] and [text][api]\n\n```\n## no heading\n```\n\n[docs]: https://example.com/docs\n"
                         "[api]: https://example.com/api")


@unittest.skipIf(os.name == "nt", "the stand-ins for gh and gpg are scripts")
class PublishTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo, self.origin, self.state = self.tmp / "brand", self.tmp / "example-co/brand.git", self.tmp / "gh.json"
        programs = self.tmp / "bin"
        programs.mkdir()
        for name, text in (("gh", GH.format(python=sys.executable)), ("gpg", GPG), ("ssh", SSH)):
            (programs / name).write_text(text)
            (programs / name).chmod(0o755)
        self.env = {key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "GITHUB_", "GH_"))}
        self.env.update(PATH=f"{programs}{os.pathsep}{os.environ['PATH']}", GH_STATE=str(self.state), GH_TOKEN="x", SSH_ROOT=str(self.tmp),
                        GIT_SSH=str(programs / "ssh"),  # a Git with a built-in path of ssh does not search PATH
                        GIT_CONFIG_GLOBAL=str(self.tmp / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        (self.tmp / "gitconfig").write_text(
            "[user]\n\tname = Example\n\temail = dev@example.com\n\tsigningkey = x\n[gpg]\n\tprogram = "
            f"{programs / 'gpg'}\n[init]\n\tdefaultBranch = main\n")
        self.git("init", "--quiet", "--bare", str(self.origin), cwd=self.tmp)
        self.git("init", "--quiet", str(self.repo), cwd=self.tmp)
        self.git("remote", "add", "origin", "git@github-work:example-co/brand.git")
        self.write("VERSION", "1.0.0\n")
        self.write("CHANGELOG.md", CHANGELOG)
        self.write("scripts/check", '#!/bin/sh\necho "gate token=$GH_TOKEN"\n').chmod(0o755)
        self.write("dist/logo.svg", "<svg/>\n")
        oc_release.write_manifest(self.repo / "dist", "example-co/brand", "1.0.0")
        self.commit()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, rel, text):
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def commit(self, push=True):
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "chore: x")
        if push:
            self.git("push", "--quiet", "origin", "HEAD:refs/heads/main")

    def publish(self, *args, **env):
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools/oc_publish.py"), str(self.repo), *args],
                              env={**self.env, **env}, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def gh(self):
        return json.loads(self.state.read_text())

    def tags(self, folder):
        return self.git("tag", "--list", cwd=folder)

    def test_the_tool_leaves_no_bytecode_in_its_own_release(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("oc_publish.py", "oc_release.py", "oc_tools.py"):
                shutil.copy(ROOT / "tools" / name, folder)
            environment = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
            subprocess.run([sys.executable, f"{folder}/oc_publish.py", "--help"], env=environment, check=True,
                           capture_output=True)
            self.assertFalse((Path(folder) / "__pycache__").exists())

    def test_a_dry_run_writes_files_and_creates_no_tag(self):
        code, out = self.publish("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("gate token=\n", out)  # the gate sees no token
        self.assertEqual(self.tags(self.repo), "")
        self.assertIn("see [the logo]", (self.repo / "release/example-co-brand-v1.0.0-notes.txt").read_text())
        with zipfile.ZipFile(self.repo / "release/example-co-brand-v1.0.0.zip") as archive:
            self.assertEqual(archive.namelist(), ["example-co-brand-v1.0.0/logo.svg", "example-co-brand-v1.0.0/manifest.json"])
        self.assertEqual(self.git("status", "--porcelain"), "")  # release/ ignores itself

    def test_without_publish_nothing_leaves_the_computer(self):
        code, out = self.publish("--title", "Example Co")
        self.assertEqual(code, 0, out)
        self.assertIn("nothing is pushed", out)
        self.assertIn("BEGIN PGP SIGNATURE", self.git("cat-file", "tag", "v1.0.0"))
        self.assertEqual(self.tags(self.origin), "")
        self.assertFalse(self.state.exists())

    def test_publish_and_run_again(self):
        code, out = self.publish("--publish", "--title", "Example Co")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tags(self.origin), "v1.0.0")
        self.assertEqual((self.gh()["log"], self.gh()["title"]), (["view", "view", "create"], "Example Co v1.0.0"))
        self.assertTrue(self.gh()["notes"].startswith("First release"))
        self.assertEqual(self.gh()["repo"], "github.com/example-co/brand")
        code, out = self.publish("--publish")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.gh()["log"], ["view", "view", "create", "view", "view"])

    def test_a_broken_run_is_completed(self):
        self.publish()  # the tag exists, nothing is pushed
        self.state.write_text(json.dumps({"log": [], "release": {"assets": [], "isDraft": True}}))
        code, out = self.publish("--publish")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.gh()["log"], ["view", "view", "upload", "edit"])
        self.assertFalse(self.gh()["release"]["isDraft"])

    def test_a_published_file_is_never_replaced(self):
        name = "example-co-brand-v1.0.0.zip"
        self.state.write_text(json.dumps({"log": [], "release": {"assets": [{"name": name, "digest": "sha256:0"}],
                                                                 "isDraft": False}}))
        code, out = self.publish("--publish")
        self.assertEqual(code, 1)
        self.assertIn("never replaced", out)
        self.assertEqual(self.gh()["log"], ["view", "view"])

    def test_a_draft_with_a_broken_upload_is_completed(self):
        name = "example-co-brand-v1.0.0.zip"
        self.state.write_text(json.dumps({"log": [], "release": {"assets": [{"name": name, "digest": None}],
                                                                 "isDraft": True}}))
        code, out = self.publish("--publish")
        self.assertEqual(code, 0, out)
        release = self.gh()["release"]
        self.assertFalse(release["isDraft"])
        self.assertEqual([asset["name"] for asset in release["assets"]], [name])
        self.assertTrue(release["assets"][0]["digest"].startswith("sha256:"))

    def test_what_another_run_published_during_the_gate_counts(self):
        self.assertEqual(self.publish("--publish")[0], 0)
        release = self.state.read_text()
        self.state.write_text(json.dumps({"log": [], "release": None}))
        published = self.tmp / "published.json"
        published.write_text(release)
        code, out = self.publish("--publish", "--gate", f"cp {published} {self.state}")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.gh()["log"].count("create"), 1)

    def test_the_tag_marks_the_commit_that_was_checked(self):
        checked = self.git("rev-parse", "HEAD")
        self.refused("HEAD moved while the check gate ran", "--publish", "--gate", "git commit -q --allow-empty -m x")
        self.assertEqual((self.tags(self.repo), self.tags(self.origin)), ("", ""))
        self.git("reset", "--quiet", "--hard", checked)
        self.assertEqual(self.publish("--publish")[0], 0)
        self.assertEqual(self.git("rev-parse", "v1.0.0^{commit}"), checked)

    def test_a_tag_with_the_name_of_the_main_branch_proves_nothing(self):
        self.git("commit", "--quiet", "--allow-empty", "-m", "not merged")
        self.git("tag", "main")
        self.git("push", "--quiet", "origin", "refs/tags/main")
        self.git("tag", "--delete", "main")
        self.refused("HEAD is not on main of origin", "--publish")

    def refused(self, text, *args, **env):
        code, out = self.publish(*args, **env)
        self.assertEqual(code, 1, out)
        self.assertIn(text, out)
        self.assertNotIn("Traceback", out)

    def test_what_stands_against_a_release(self):
        self.write("new.txt", "x")
        self.refused("uncommitted changes")
        (self.repo / "new.txt").unlink()
        self.write("scripts/check", "#!/bin/sh\nexit 3\n")
        self.commit(push=False)
        self.refused("failed with exit code 3")
        self.assertEqual(self.tags(self.repo), "")
        self.refused("HEAD is not on main of origin", "--publish", "--gate", "true")
        self.write("scripts/check", "#!/bin/sh\necho x > made.txt\n")
        self.commit()
        self.refused("after the check gate")
        (self.repo / "made.txt").unlink()
        self.refused("the pushed tag v1.0 is not v1.0.0", "--publish", GITHUB_REF_TYPE="tag", GITHUB_REF_NAME="v1.0")
        self.git("tag", "v1.0.0")
        self.refused("no annotated tag", "--gate", "true")
        self.git("tag", "--delete", "v1.0.0")
        self.git("tag", "-a", "v1.0.0", "-m", "x", "HEAD~1")
        self.refused("marks another commit", "--gate", "true")
        (self.repo / "scripts/check").unlink()
        self.git("tag", "--delete", "v1.0.0")
        self.commit()
        self.refused("name the check gate with --gate")
        self.write("VERSION", "1.1.0\n")
        self.commit()
        self.refused("no section ## [1.1.0]")
        self.write("CHANGELOG.md", CHANGELOG.replace("1.0.0", "1.1.0"))
        self.commit()
        self.refused("dist/ holds version 1.0.0")
        self.write("dist/logo.svg", "<svg></svg>\n")
        self.commit()
        self.refused("dist/ is no complete release")

    def test_the_release_goes_to_the_repository_of_origin(self):
        self.git("remote", "add", "upstream", "https://github.com/another-org/brand.git")  # gh alone prefers it
        code, out = self.publish("--publish", GH_REPO="another-org/brand")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.gh()["repo"], "github.com/example-co/brand")

    def test_the_address_of_origin_names_the_repository(self):
        repo = oc_publish.Repository(self.repo)
        with mock.patch.dict(os.environ, self.env, clear=True):
            for url in ("https://github.com/example-co/brand.git", "https://x-access-token:secret@github.com/example-co/brand",
                        "https://github.com/example-co/brand/", "git@github.com:example-co/brand.git",
                        "github-work:example-co/brand", "ssh://git@github.com/example-co/brand.git",
                        "ssh://git@ssh.github.com:443/example-co/brand.git"):
                self.git("remote", "set-url", "origin", url)
                self.assertEqual(oc_publish.github_repository(repo), "github.com/example-co/brand", url)
            self.git("remote", "set-url", "origin", "https://git.example.com:8443/example-co/my.brand.git")
            self.assertEqual(oc_publish.github_repository(repo), "git.example.com/example-co/my.brand")
            for url in (str(self.origin), "../brand.git", "https://secret@github.com/brand.git", "https://github.com/a/b/c"):
                self.git("remote", "set-url", "origin", url)
                with self.assertRaisesRegex(oc_publish.Refused, "names no repository on GitHub") as refused:
                    oc_publish.github_repository(repo)
                self.assertNotIn("secret", str(refused.exception))

    def test_a_missing_login_shows_before_the_gate_and_the_push(self):
        code, out = self.publish("--publish", GH_FAILS="1")
        self.assertEqual(code, 1, out)
        self.assertIn("gh auth login", out)
        self.assertNotIn("running", out)
        self.assertEqual((self.tags(self.repo), self.tags(self.origin)), ("", ""))

    def test_a_tag_that_only_origin_has_is_fetched(self):
        self.git("tag", "-a", "v1.0.0", "-m", "first")
        self.git("push", "--quiet", "origin", "v1.0.0")
        self.git("tag", "--delete", "v1.0.0")
        for args in ((), ("--dry-run",), ("--publish",)):
            self.refused("run git fetch origin tag v1.0.0", *args)
            self.assertEqual(self.tags(self.repo), "")
        self.git("fetch", "--quiet", "origin", "tag", "v1.0.0")
        code, out = self.publish("--publish")
        self.assertEqual(code, 0, out)

    def test_another_tag_on_origin_never_moves(self):
        self.git("tag", "-a", "v1.0.0", "-m", "first")
        self.git("push", "--quiet", "origin", "v1.0.0")
        self.git("tag", "--delete", "v1.0.0")
        self.git("tag", "-a", "v1.0.0", "-m", "second")
        self.refused("a published tag never moves", "--publish")

    def test_a_tag_that_was_never_pushed_may_go(self):
        self.git("tag", "-a", "v1.0.0", "-m", "x")
        self.write("new.txt", "x")
        self.commit()
        self.refused("if it was never pushed, delete it with git tag -d v1.0.0")
        self.git("push", "--quiet", "origin", "v1.0.0")
        self.refused("check that commit out, or raise VERSION")

    def test_without_an_origin_the_tag_is_created(self):
        self.git("remote", "remove", "origin")
        code, out = self.publish()
        self.assertEqual(code, 0, out)
        self.assertIn("origin cannot be asked", out)
        self.assertEqual(self.tags(self.repo), "v1.0.0")

    def test_a_dist_that_git_ignores_is_no_release(self):
        self.write(".gitignore", "dist/\n")
        self.git("rm", "-r", "--quiet", "--cached", "dist")
        self.commit()
        self.refused("are not in the commit, such as dist/")

    def test_one_ignored_file_of_dist_is_enough_to_refuse(self):
        self.write("dist/build/notes.txt", "x")
        oc_release.write_manifest(self.repo / "dist", "example-co/brand", "1.0.0")
        self.write(".gitignore", "build/\n")
        self.commit()
        self.refused("1 file(s) of dist/ are not in the commit, such as dist/build/notes.txt")

    def test_line_endings_that_git_converts_are_refused(self):
        self.write(".gitattributes", "* text=auto eol=lf\n")
        (self.repo / "dist/OFL.txt").write_bytes(b"licence\r\n")
        oc_release.write_manifest(self.repo / "dist", "example-co/brand", "1.0.0")
        self.commit()
        self.assertEqual((oc_release.verify(self.repo / "dist"), self.git("status", "--porcelain")), ([], ""))
        self.refused("the commit holds another dist/ than the working tree: OFL.txt: ", "--publish")
        self.write(".gitattributes", "* text=auto eol=lf\ndist/** -text\n")
        self.git("add", "--renormalize", "dist")
        self.commit()
        code, out = self.publish("--publish")
        self.assertEqual(code, 0, out)

    def test_an_executable_bit_that_git_does_not_record_is_refused(self):
        self.git("config", "core.fileMode", "false")
        self.write("dist/hook", "#!/bin/sh\n").chmod(0o755)
        oc_release.write_manifest(self.repo / "dist", "example-co/brand", "1.0.0", executable=["hook"])
        self.commit()
        self.refused("hook: must be executable", "--publish")
        self.git("update-index", "--chmod=+x", "dist/hook")
        self.git("commit", "--quiet", "-m", "fix: x")
        self.assertEqual(self.publish("--dry-run")[0], 0)

    def test_what_git_was_told_to_overlook_is_refused(self):
        self.write("VERSION", "1.1.0\n")
        self.write("CHANGELOG.md", CHANGELOG.replace("1.0.0", "1.1.0"))
        self.git("update-index", "--assume-unchanged", "dist/manifest.json")
        oc_release.write_manifest(self.repo / "dist", "example-co/brand", "1.1.0")
        self.commit()
        self.refused("the commit holds another dist/ than the working tree: manifest.json says example-co/brand 1.0.0",
                     "--publish")

    def test_a_linked_changelog_is_named(self):
        self.write("docs/CHANGELOG.md", CHANGELOG)
        (self.repo / "CHANGELOG.md").unlink()
        (self.repo / "CHANGELOG.md").symlink_to("docs/CHANGELOG.md")
        self.commit()
        self.refused("CHANGELOG.md is a symbolic link; put the file itself there")

    def test_a_changelog_that_git_ignores_does_not_count(self):
        self.write(".gitignore", "CHANGELOG.md\n")
        self.git("rm", "--quiet", "--cached", "CHANGELOG.md")
        self.commit()
        self.refused("CHANGELOG.md of the commit has no section ## [1.0.0]")

    def test_the_zip_holds_the_commit_and_not_what_the_gate_left(self):
        self.write(".gitignore", "__pycache__/\n")
        self.write("scripts/check", "#!/bin/sh\nmkdir -p dist/__pycache__ && echo x > dist/__pycache__/x.pyc\n")
        self.commit()
        code, out = self.publish("--publish")
        self.assertEqual(code, 0, out)
        with zipfile.ZipFile(self.repo / "release/example-co-brand-v1.0.0.zip") as archive:
            self.assertEqual(archive.namelist(), ["example-co-brand-v1.0.0/logo.svg", "example-co-brand-v1.0.0/manifest.json"])

    def test_untracked_files_count_whatever_git_is_set_to_show(self):
        self.git("config", "status.showUntrackedFiles", "no")
        self.write("new.txt", "x")
        self.refused("uncommitted changes")

    def test_the_gate_sees_no_token_of_the_job(self):
        code, out = self.publish("--dry-run", "--gate", "env", **{name: "hidden-value" for name in oc_publish.TOKENS})
        self.assertEqual(code, 0, out)
        self.assertNotIn("hidden-value", out)

    def test_a_manifest_without_version_is_refused_without_a_traceback(self):
        manifest = json.loads((self.repo / "dist/manifest.json").read_text())
        del manifest["version"]
        self.write("dist/manifest.json", json.dumps(manifest))
        self.commit()
        self.refused("manifest.json has no version X.Y.Z")

    def test_an_own_gitignore_in_release_stays(self):
        self.write("release/.gitignore", "*.zip\n*.md\n")
        self.commit()
        for _ in range(2):  # the notes it does not name are no uncommitted change of the next run
            code, out = self.publish("--dry-run")
            self.assertEqual(code, 0, out)
        self.assertEqual((self.repo / "release/.gitignore").read_text(), "*.zip\n*.md\n")

    def test_a_wrong_command_line(self):
        self.assertEqual(self.publish("--nope")[0], 2)
        self.assertEqual(self.publish("--publish", "--dry-run")[0], 2)

    def test_the_script_runs_from_any_folder(self):
        script = self.write("scripts/release", oc_publish.script(str(ROOT / "tools/oc_publish.py"), "Example's Co"))
        script.chmod(0o755)
        self.commit()
        done = subprocess.run([str(script), "--dry-run"], cwd=self.tmp, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("Example's Co v1.0.0", done.stdout)


if __name__ == "__main__":
    unittest.main()
