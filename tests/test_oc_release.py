import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path, PureWindowsPath
from unittest import mock

from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import oc_release  # noqa: E402

PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000002000000030806000000"
    "9d74661a0000000d49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dist = Path(self.tmp.name) / "dist"
        (self.dist / "logo").mkdir(parents=True)
        (self.dist / "logo/a.svg").write_text("<svg/>\n")
        (self.dist / "logo/a-2.png").write_bytes(PNG_1X1)
        (self.dist / "hook").write_text("#!/bin/sh\n")
        (self.dist / "hook").chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        oc_release.write_manifest(
            self.dist, "example-co/brand", "1.0.0", executable=["hook"],
            standard={"name": "openconventions/brand-base", "version": "0.1.0"},
        )
        oc_release.write_sha256sums(self.dist)

    def test_manifest_lists_every_file_with_hash_and_png_size(self):
        self.build()
        manifest = json.loads((self.dist / "manifest.json").read_text())
        self.assertEqual(sorted(manifest["files"]), ["hook", "logo/a-2.png", "logo/a.svg"])
        self.assertEqual(manifest["files"]["logo/a-2.png"]["width"], 2)
        self.assertEqual(manifest["files"]["logo/a-2.png"]["height"], 3)
        self.assertEqual(manifest["executable"], ["hook"])

    def test_verify_accepts_an_intact_release(self):
        self.build()
        self.assertEqual(oc_release.verify(self.dist), [])

    def test_verify_reports_changed_missing_stray_and_mode(self):
        self.build()
        (self.dist / "logo/a.svg").write_text("<svg>changed</svg>\n")
        (self.dist / "stray.txt").write_text("x\n")
        (self.dist / "hook").chmod(0o644)
        (self.dist / "logo/a-2.png").unlink()
        problems = "\n".join(oc_release.verify(self.dist))
        self.assertIn("logo/a.svg: content differs", problems)
        self.assertIn("stray.txt: present but not listed", problems)
        self.assertIn("logo/a-2.png: listed but missing", problems)
        self.assertIn("hook: must be executable", problems)

    def test_verify_reports_a_broken_manifest_instead_of_failing(self):
        self.build()
        manifest = json.loads((self.dist / "manifest.json").read_text())
        del manifest["files"]["logo/a.svg"]["sha256"]
        manifest["files"]["hook"]["bytes"] = 1
        (self.dist / "manifest.json").write_text(json.dumps(manifest))
        problems = "\n".join(oc_release.verify(self.dist))
        self.assertIn("logo/a.svg: the manifest entry has no sha256", problems)
        self.assertIn("hook: size differs", problems)
        self.assertIn("SHA256SUMS: does not match", problems)
        (self.dist / "manifest.json").write_text("[]")
        self.assertIn("has no files table", "\n".join(oc_release.verify(self.dist)))

    def test_verify_reports_broken_executable_entries_and_changed_sums(self):
        self.build()
        manifest = json.loads((self.dist / "manifest.json").read_text())
        manifest["executable"] = [1, "../../outside"]
        (self.dist / "manifest.json").write_text(json.dumps(manifest))
        problems = "\n".join(oc_release.verify(self.dist))
        self.assertIn("executable entry 1 is not a file", problems)
        self.assertIn("executable entry '../../outside' is not a file", problems)
        del manifest["executable"]
        (self.dist / "manifest.json").write_text(json.dumps(manifest))
        self.assertNotIn("executable", "\n".join(oc_release.verify(self.dist)))
        manifest["executable"] = "hook"
        (self.dist / "manifest.json").write_text(json.dumps(manifest))
        self.assertIn("executable is not a list", "\n".join(oc_release.verify(self.dist)))
        self.build()
        (self.dist / "SHA256SUMS").write_text("0  hook\n")
        self.assertEqual(oc_release.verify(self.dist), ["SHA256SUMS: does not match the files of the release"])

    def test_a_release_from_before_the_contract_verifies_with_a_warning_and_every_hash(self):
        self.build()
        self.assertEqual(oc_release.advice(self.dist), [])
        manifest = json.loads((self.dist / "manifest.json").read_text())
        del manifest["executable"]
        (self.dist / "manifest.json").write_text(json.dumps(manifest))
        (self.dist / "SHA256SUMS").unlink()
        self.assertEqual(oc_release.verify(self.dist), [])
        self.assertIn("no list of executable files", oc_release.advice(self.dist)[0])
        (self.dist / "hook").write_text("changed")
        self.assertEqual(oc_release.verify(self.dist), ["hook: content differs from the manifest"])

    def test_verify_skips_the_executable_bit_where_the_file_system_has_none(self):
        self.build()
        (self.dist / "hook").chmod(0o644)
        with mock.patch.object(oc_release, "_EXECUTABLE_BITS", False):
            self.assertEqual(oc_release.verify(self.dist), [])
            manifest = json.loads((self.dist / "manifest.json").read_text())
            manifest["executable"] = ["missing"]
            (self.dist / "manifest.json").write_text(json.dumps(manifest))
            self.assertIn("executable entry 'missing' is not a file", "\n".join(oc_release.verify(self.dist)))

    def test_text_files_are_written_with_lf_line_endings_on_every_system(self):
        calls = []
        original = Path.write_text

        def write_text(path, data, *args, **kwargs):
            calls.append((path.name, kwargs.get("newline")))
            return original(path, data, *args, **kwargs)

        with mock.patch.object(Path, "write_text", autospec=True, side_effect=write_text):
            self.build()
        self.assertEqual(sorted(calls), [("SHA256SUMS", "\n"), ("manifest.json", "\n")])

    def test_semver_has_no_leading_zeros(self):
        for version in ("0.1.0", "1.10.0", "10.0.0-rc.1"):
            self.assertRegex(version, oc_release.SEMVER)
        for version in ("01.0.0", "1.02.0", "1.0.00", "1.0", "v1.0.0"):
            self.assertNotRegex(version, oc_release.SEMVER)
        schema = json.loads((Path(__file__).resolve().parent.parent / "schemas/v1/manifest.schema.json").read_text())
        self.build()
        manifest = json.loads((self.dist / "manifest.json").read_text())
        self.assertFalse(list(Draft202012Validator(schema).iter_errors(manifest)))
        for field in ({"version": "01.0.0"}, {"standard": {"name": "openconventions/brand-base", "version": "0.01.0"}}):
            errors = list(Draft202012Validator(schema).iter_errors({**manifest, **field}))
            self.assertTrue(errors, field)

    def test_the_order_of_files_does_not_depend_on_the_system(self):
        (self.dist / "LICENSES").mkdir()
        (self.dist / "LICENSES/X.txt").write_text("x\n")
        self.build()
        sums = (self.dist / "SHA256SUMS").read_text()
        self.assertEqual([line[66:] for line in sums.splitlines()],
                         ["LICENSES/X.txt", "hook", "logo/a-2.png", "logo/a.svg", "manifest.json"])
        archive = oc_release.deterministic_zip(self.dist, Path(self.tmp.name) / "a.zip", "x").read_bytes()
        with mock.patch.object(Path, "__lt__", lambda a, b: PureWindowsPath(a) < PureWindowsPath(b)):
            self.assertLess(self.dist / "hook", self.dist / "LICENSES")  # as on Windows
            self.assertEqual(oc_release.verify(self.dist), [])
            self.build()
            again = oc_release.deterministic_zip(self.dist, Path(self.tmp.name) / "b.zip", "x").read_bytes()
        self.assertEqual((self.dist / "SHA256SUMS").read_text(), sums)
        self.assertEqual(again, archive)
        # A list in another order, as an earlier version wrote it on Windows, is right too.
        (self.dist / "SHA256SUMS").write_text("\n".join(reversed(sums.splitlines())) + "\n")
        self.assertEqual(oc_release.verify(self.dist), [])
        (self.dist / "SHA256SUMS").write_bytes(b"\xff\xfe")
        self.assertEqual(oc_release.verify(self.dist), ["SHA256SUMS: does not match the files of the release"])
        (self.dist / "SHA256SUMS").write_bytes(sums.replace("\n", "\r\n").encode())
        self.assertEqual(oc_release.verify(self.dist), [])
        for wrong in (sums + sums.splitlines()[0] + "\n", sums.partition("\n")[2], sums + "0\n"):
            (self.dist / "SHA256SUMS").write_text(wrong)
            self.assertEqual(oc_release.verify(self.dist), ["SHA256SUMS: does not match the files of the release"])

    def test_verify_reports_what_the_schema_requires(self):
        self.build()
        (self.dist / "SHA256SUMS").unlink()
        manifest = json.loads((self.dist / "manifest.json").read_text())
        del manifest["name"], manifest["files"]["hook"]["bytes"]
        manifest["version"] = "1.0"
        (self.dist / "manifest.json").write_text(json.dumps(manifest))
        self.assertEqual(oc_release.verify(self.dist), ["manifest.json has no name", "manifest.json has no version X.Y.Z",
                                                        "hook: the manifest entry has no bytes"])

    def test_verify_refuses_a_folder_that_is_a_link(self):
        self.build()
        link = Path(self.tmp.name) / "link"
        link.symlink_to(self.dist)
        self.assertEqual(oc_release.verify(link), ["is a symbolic link; a release is a folder of its own"])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "the system has no named pipes")
    def test_a_pipe_is_a_problem_and_never_read(self):
        self.build()
        os.mkfifo(self.dist / "pipe")
        self.assertEqual(oc_release.verify(self.dist), ["pipe: is neither a file nor a folder"])
        (self.dist / "manifest.json").unlink()
        os.mkfifo(self.dist / "manifest.json")
        self.assertEqual(oc_release.verify(self.dist), ["no readable manifest.json: it is no regular file"])
        vendir = self.write_vendir(self.VENDIR)
        (self.dist / "manifest.json").unlink()
        (self.dist / "manifest.json").symlink_to(self.dist / "pipe")
        self.assertEqual(oc_release.verify(self.dist), ["no readable manifest.json: it is no regular file"])
        self.assertIsNone(oc_release.vendir_ref_problem(vendir, self.dist))
        self.assertEqual(oc_release.advice(self.dist), [])
        self.assertIn("holds no release", oc_release.replace_problem(self.dist, "example-co/brand"))
        self.assertIsNone(oc_release.vendir_contents(self.dist / "pipe"))

    def test_deep_nesting_is_a_problem_and_no_crash(self):
        self.build()
        (self.dist / "manifest.json").write_text("[" * 100000)
        self.assertEqual(len(oc_release.verify(self.dist)), 1)
        self.assertIn("no readable manifest.json", oc_release.verify(self.dist)[0])
        nested = "".join("  " * depth + "a:\n" for depth in range(3000))
        self.assertIsNone(oc_release.vendir_contents(self.write_vendir(nested)))

    def test_replace_problem(self):
        self.assertIsNone(oc_release.replace_problem(self.dist.parent / "new", "example-co/brand"))
        self.assertIn("holds no release", oc_release.replace_problem(self.dist, "example-co/brand"))
        self.build()
        self.assertIsNone(oc_release.replace_problem(self.dist, "example-co/brand"))
        self.assertIn("holds the release", oc_release.replace_problem(self.dist, "example-co/other"))
        self.assertIn("not a folder", oc_release.replace_problem(self.dist / "hook", "example-co/brand"))
        link = self.dist.parent / "link"
        link.symlink_to(self.dist)
        self.assertIn("symbolic link", oc_release.replace_problem(link, "example-co/brand"))

    def test_sha256sums_matches_sha256sum(self):
        self.build()
        result = subprocess.run(
            ["sha256sum", "--check", "--quiet", "SHA256SUMS"], cwd=self.dist, capture_output=True
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_verify_refuses_symbolic_links(self):
        self.build()
        outside = Path(self.tmp.name) / "outside.py"
        outside.write_text("print('foreign')\n")
        (self.dist / "logo/a.svg").unlink()
        (self.dist / "logo/a.svg").symlink_to(self.dist / "hook")  # same name, now a link
        (self.dist / "tools").symlink_to(Path(self.tmp.name))      # a folder link
        problems = oc_release.verify(self.dist)
        self.assertEqual(problems, ["logo/a.svg: is a symbolic link; a release holds no links",
                                    "tools: is a symbolic link; a release holds no links"])

    def test_problems_name_no_folder(self):
        self.assertEqual([p.split(":")[0] for p in oc_release.verify(self.dist)], ["no readable manifest.json"])
        code, out, _ = self.cli("verify", self.dist)
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith(f"{self.dist}: no readable manifest.json: "), out)
        self.assertNotIn(f"{self.dist}: {self.dist}", out)

    def cli(self, *args):
        tool = Path(__file__).resolve().parent.parent / "tools" / "oc_release.py"
        result = subprocess.run([sys.executable, str(tool), *map(str, args)], capture_output=True, text=True)
        return result.returncode, result.stdout, result.stderr

    def test_command_line_help_and_usage_errors(self):
        for flag in ("--help", "-h"):
            code, out, _ = self.cli(flag)
            self.assertEqual(code, 0)
            self.assertIn("verify [--vendir <vendir.yml>] <dist> [<dist> ...]", out)
        for args in ((), ("verify",), ("verify", "--json", self.dist), ("verify", "--vendir", self.dist),
                     ("unknown", self.dist)):
            code, out, err = self.cli(*args)
            self.assertEqual((code, out), (2, ""), args)
            self.assertIn("wrong command line", err)
            self.assertIn("verify [--vendir <vendir.yml>] <dist>", err)

    def test_verify_takes_several_folders(self):
        self.build()
        other = Path(self.tmp.name) / "other"
        shutil.copytree(self.dist, other)
        code, out, _ = self.cli("verify", self.dist, other)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.splitlines(), [f"verify: {self.dist}: ok", f"verify: {other}: ok"])
        (other / "logo/a.svg").write_text("<svg changed/>\n")
        code, out, _ = self.cli("verify", self.dist, other)
        self.assertEqual(code, 1)
        self.assertIn(f"{other}: logo/a.svg: content differs from the manifest", out)
        self.assertIn(f"verify: {self.dist}: ok", out)
        self.assertIn(f"verify: {other}: 2 problem(s)", out)

    def test_glob_patterns_of_vendir(self):
        match = oc_release.glob_match
        self.assertTrue(match("dist/**/*", "dist/a"))
        self.assertTrue(match("dist/**/*", "dist/a/b/c.svg"))
        self.assertFalse(match("dist/**/*", "src/a"))
        self.assertTrue(match("dist/logo/*.svg", "dist/logo/a.svg"))
        self.assertFalse(match("dist/logo/*.svg", "dist/logo/x/a.svg"))
        self.assertTrue(match("dist/**/a.svg", "dist/a.svg"))
        self.assertTrue(match("dist/{manifest.json,LICENSES/**}", "dist/LICENSES/CC0-1.0.txt"))
        self.assertTrue(match("dist/a-[0-9].png", "dist/a-2.png"))
        self.assertFalse(match("dist/a-[^0-9].png", "dist/a-2.png"))
        self.assertTrue(match("dist/a-[!0-9].png", "dist/a-2.png"))  # only ^ negates in doublestar 1
        self.assertFalse(match("dist/a?svg", "dist/a/svg"))
        self.assertFalse(match("dist/a[^b]svg", "dist/a/svg"))
        self.assertFalse(match("dist/**.svg", "dist/logo/a.svg"))  # ** spans folders only as a whole part
        self.assertTrue(match("dist/**.svg", "dist/a.svg"))
        self.assertTrue(match("dist/**", "dist/a/b"))
        self.assertFalse(match("dist/**", "dist"))
        self.assertTrue(match("dist/\\*", "dist/*") and not match("dist/\\*", "dist/a"))
        for path, found in (("a.png", True), ("a.svg", True), ("a.webp", True), ("a.pdf", False)):
            self.assertEqual(match("*.{png,{svg,webp}}", path), found, path)
        for pattern in ("./dist/**/*", "/dist/**", "dist//a.svg", "dist/**/"):  # vendir joins it to a folder
            self.assertTrue(match(pattern, "dist/a.svg"), pattern)
        self.assertFalse(match("dist/{**/*.svg,x}", "dist/a/b/c.svg"))  # out of braces, ** is a *
        self.assertTrue(match("dist/{**/*.svg,x}", "dist/a/c.svg"))
        self.assertTrue(match("**/" * 40 + "a", "/".join("b" * 30) + "/a"))
        with self.assertRaisesRegex(re.error, "too many alternatives"):
            match("{a,b}" * 40, "a")
        with self.assertRaises(re.error):
            match("{a,b}" * 2000, "a")
        for pattern in ("a{b", "a[b", "a[]", "a[-b]", "a[b-]", "a\\"):
            with self.assertRaises(re.error, msg=pattern):
                match(pattern, "a")

    def subset(self, keep):
        """The release with only the files keep (and the manifest) left, as includePaths would vendor it."""
        self.build()
        for path in list(self.dist.rglob("*")):
            rel = path.relative_to(self.dist).as_posix()
            if path.is_file() and rel not in keep and rel != "manifest.json":
                path.unlink()

    def test_a_subset_verifies_against_its_selection(self):
        self.subset({"logo/a.svg", "SHA256SUMS"})
        include = ["dist/manifest.json", "dist/SHA256SUMS", "dist/logo/*.svg"]
        self.assertEqual(oc_release.verify(self.dist, include, root="dist"), [])
        self.assertIn("hook: listed but missing", oc_release.verify(self.dist))  # in full, it is incomplete
        # A selected file that is missing, a pattern that selects nothing, a stray and a changed file count.
        problems = oc_release.verify(self.dist, [*include, "dist/logo/*.png", "dist/fonts/**"], root="dist")
        self.assertEqual(problems, ["logo/a-2.png: listed but missing",
                                    "the pattern 'dist/fonts/**' of includePaths selects no file of the release"])
        (self.dist / "logo/b.svg").write_text("<svg/>\n")
        (self.dist / "logo/a.svg").write_text("<svg changed/>\n")
        problems = oc_release.verify(self.dist, include, root="dist")
        self.assertIn("logo/b.svg: present but not listed", problems)
        self.assertIn("logo/a.svg: content differs from the manifest", problems)
        self.assertIn("SHA256SUMS: does not match the files of the release", problems)

    def test_a_subset_by_exclusion_and_its_executable_files(self):
        self.subset({"logo/a.svg", "logo/a-2.png"})
        self.assertEqual(oc_release.verify(self.dist, exclude=["hook", "SHA256SUMS"]), [])
        self.assertEqual(oc_release.verify(self.dist, exclude=["SHA256SUMS"]),
                         ["hook: listed but missing", "hook: must be executable"])

    def test_a_pattern_that_is_not_valid_is_a_problem(self):
        self.subset({"logo/a.svg"})
        self.assertEqual(oc_release.verify(self.dist, ["dist/[z-a].svg"], root="dist"),
                         ["the pattern 'dist/[z-a].svg' is not valid: bad character range z-a at position 5"])
        self.assertTrue(oc_release.verify(self.dist, exclude=["[]a]"])[0].startswith("the pattern '[]a]' is not valid"))
        vendir = self.write_vendir(self.VENDIR.replace("dist/logo/*.svg", "dist/logo/[z-a]"))
        code, out, _ = self.cli("verify", "--vendir", vendir, self.dist)
        self.assertEqual(code, 1)
        self.assertIn("is not valid", out)

    def write_vendir(self, text):
        vendir = Path(self.tmp.name) / "vendir.yml"
        vendir.write_text(text)
        return vendir

    VENDIR = """# Vendored releases.
apiVersion: vendir.k14s.io/v1alpha1
kind: Config
directories:
  - path: .
    contents:
      - path: dist # the brand, in part
        git:
          url: "https://git.example.com/example-co/brand.git"
          ref: v1.0.0
        includePaths:
          - dist/manifest.json
          - 'dist/logo/*.svg'
        newRootPath: dist
      - path: other
        directory:
          path: ../other/dist
"""

    def test_vendir_contents_are_read_in_the_block_form(self):
        contents = oc_release.vendir_contents(self.write_vendir(self.VENDIR))
        self.assertEqual(contents, [
            {"folder": "dist", "source": "git", "url": "https://git.example.com/example-co/brand.git", "ref": "v1.0.0",
             "include": ["dist/manifest.json", "dist/logo/*.svg"], "exclude": [], "root": "dist"},
            {"folder": "other", "source": "directory", "url": None, "ref": None, "include": [], "exclude": [], "root": ""},
        ])
        for unread in ("directories: [{path: external}]\n", "a: &x 1\nb: *x\n", "a: |\n  text\n",
                       "directories:\n\t- path: x\n", "a: 1\na: 2\n"):
            self.assertIsNone(oc_release.vendir_contents(self.write_vendir(unread)), unread)
        self.assertIsNone(oc_release.vendir_contents(Path(self.tmp.name) / "missing.yml"))

        lists = self.VENDIR.replace("        newRootPath: dist\n", "        legalPaths: []\n        newRootPath: dist\n")
        self.assertEqual(oc_release.vendir_contents(self.write_vendir(lists)), contents)

    def test_yaml_scalars_and_comments(self):
        text = ("directories:\n  - path: external\n    contents:\n      - path: it's # note\n        includePaths: null\n"
                "        excludePaths: ~\n        newRootPath: 'a # b' # note\n"
                "      - path: \"x \\\" # y\"\t# note\n        includePaths:\n          - 'it''s # x' # note\n          - a#b\n")
        contents = oc_release.vendir_contents(self.write_vendir(text))
        self.assertEqual([(c["folder"], c["include"], c["exclude"], c["root"]) for c in contents],
                         [("external/it's", [], [], "a # b"), ('external/x " # y', ["it's # x", "a#b"], [], "")])

    def test_a_comment_right_after_a_key_is_no_value(self):
        text = self.VENDIR.replace("git:", "git: # the source").replace("includePaths:", "includePaths: # only the logo")
        text = text.replace("directories:", "directories: # all").replace("newRootPath: dist", "newRootPath: # none")
        contents = oc_release.vendir_contents(self.write_vendir(text))
        self.assertEqual((contents[0]["ref"], contents[0]["include"], contents[0]["root"]),
                         ("v1.0.0", ["dist/manifest.json", "dist/logo/*.svg"], ""))
        lists = "directories:\n- # one\n  path: external\n  contents:\n  - path: brand # two\n    git:\n      ref: v1.0.0\n"
        self.assertEqual(oc_release.vendir_contents(self.write_vendir(lists))[0]["folder"], "external/brand")

    def test_a_tag_without_vendir_sync_is_a_problem(self):
        self.build()
        whole = self.VENDIR.replace("        includePaths:\n          - dist/manifest.json\n"
                                    "          - 'dist/logo/*.svg'\n", "")
        self.assertIsNone(oc_release.vendir_ref_problem(self.write_vendir(whole), self.dist))
        vendir = self.write_vendir(whole.replace("ref: v1.0.0", "ref: v1.1.0"))
        code, out, _ = self.cli("verify", "--vendir", vendir, self.dist)
        self.assertEqual(code, 1)
        self.assertIn("vendir.yml names v1.1.0, but the folder holds version 1.0.0; update the folder", out)
        for ref in ("origin/main", "vnext", "0123abc"):  # no version tag: nothing to compare
            vendir = self.write_vendir(whole.replace("ref: v1.0.0", f"ref: {ref}"))
            self.assertIsNone(oc_release.vendir_ref_problem(vendir, self.dist))
        self.assertIsNone(oc_release.vendir_ref_problem(vendir, Path(self.tmp.name) / "elsewhere"))

    def test_verify_reads_the_selection_from_vendir(self):
        self.subset({"logo/a.svg"})
        vendir = self.write_vendir(self.VENDIR)
        self.assertEqual(oc_release.vendir_selection(vendir, self.dist),
                         (["dist/manifest.json", "dist/logo/*.svg"], [], "dist"))
        self.assertIsNone(oc_release.vendir_selection(vendir, Path(self.tmp.name) / "elsewhere"))
        code, out, _ = self.cli("verify", "--vendir", vendir, self.dist)
        self.assertEqual((code, out), (0, f"verify: {self.dist}: ok\n"))
        code, out, _ = self.cli("verify", self.dist)  # without vendir.yml: in full
        self.assertEqual(code, 1)
        self.assertIn("hook: listed but missing", out)
        # vendir.yml that cannot be read, or names no such folder: the folder is verified in full.
        code, out, _ = self.cli("verify", "--vendir", self.write_vendir("directories: [x]\n"), self.dist)
        self.assertEqual(code, 1)
        self.assertIn("vendir.yml: warning: not in the plain block form", out)

    def test_verify_says_when_it_cannot_compare_the_tag(self):
        self.build()
        flow = "directories:\n  - path: .\n    contents:\n      - path: dist\n        git: {url: x, ref: v9.9.9}\n"
        code, out, _ = self.cli("verify", "--vendir", self.write_vendir(flow), self.dist)
        self.assertEqual(code, 0)
        self.assertIn("warning: not in the plain block form", out)
        code, out, _ = self.cli("verify", "--vendir", Path(self.tmp.name) / "none.yml", self.dist)
        self.assertEqual(code, 1)
        self.assertIn("none.yml: does not exist", out)
        renamed = self.VENDIR.replace("- path: dist #", "- path: renamed #")
        code, out, _ = self.cli("verify", "--vendir", self.write_vendir(renamed), self.dist)
        self.assertEqual(code, 0)
        self.assertIn("vendir.yml names no such folder, so its version is not compared with a tag", out)

    def test_a_file_that_cannot_be_read_ends_with_2(self):
        self.build()
        (self.dist / "logo/a.svg").chmod(0)
        if os.access(self.dist / "logo/a.svg", os.R_OK):
            self.skipTest("this user reads every file")
        code, out, err = self.cli("verify", self.dist)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("a.svg: Permission denied", err)
        self.assertNotIn("Traceback", err)

    def test_zip_is_deterministic_and_contains_exactly_dist(self):
        self.build()
        first = oc_release.deterministic_zip(self.dist, Path(self.tmp.name) / "a.zip", "example")
        second = oc_release.deterministic_zip(self.dist, Path(self.tmp.name) / "b.zip", "example")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        names = sorted(zipfile.ZipFile(first).namelist())
        expected = sorted(
            f"example/{p.relative_to(self.dist).as_posix()}" for p in self.dist.rglob("*") if p.is_file()
        )
        self.assertEqual(names, expected)
        entries = {info.filename: info for info in zipfile.ZipFile(first).infolist()}
        self.assertEqual({info.date_time for info in entries.values()}, {(1980, 1, 1, 0, 0, 0)})
        self.assertEqual({info.create_system for info in entries.values()}, {3})
        self.assertEqual((entries["example/hook"].external_attr >> 16, entries["example/logo/a.svg"].external_attr >> 16),
                         (0o755, 0o644))

    def test_the_command_zip_packs_only_a_release_that_verifies(self):
        self.build()
        out = Path(self.tmp.name) / "a.zip"
        self.assertEqual(self.cli("zip", self.dist, out, "example")[:2], (0, f"{out}\n"))
        code, _, err = self.cli("zip", self.dist, self.dist / "a.zip", "example")
        self.assertEqual(code, 1)
        self.assertIn("would lie in the release", err)
        self.assertFalse((self.dist / "a.zip").exists())
        (self.dist / "stray").write_text("x")
        code, _, err = self.cli("zip", self.dist, Path(self.tmp.name) / "b.zip", "example")
        self.assertEqual((code, (Path(self.tmp.name) / "b.zip").exists()), (1, False))
        self.assertIn("stray: present but not listed", err)
        code, _, err = self.cli("zip", Path(self.tmp.name) / "none", out, "example")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
