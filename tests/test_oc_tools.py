import io
import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import oc_tools  # noqa: E402

FINDINGS_SCHEMA = json.loads((ROOT / "schemas/v1/findings.schema.json").read_text(encoding="utf-8"))


class FindingsTest(unittest.TestCase):
    def test_a_finding_is_its_place_and_message(self):
        finding = oc_tools.Finding("tokens.json", "has no colour", "Add one.", "warning")
        self.assertEqual(finding, "tokens.json: has no colour")
        self.assertEqual(finding.as_text(), "warning: tokens.json: has no colour\n  hint: Add one.")
        self.assertEqual(oc_tools.Finding("VERSION", "is missing").as_text(), "error: VERSION: is missing")
        self.assertEqual(finding.as_json(), {"level": "warning", "where": "tokens.json", "message": "has no colour",
                                             "hint": "Add one."})
        self.assertEqual(oc_tools.Finding("a", "b", rule="DOC-1").as_json()["rule"], "DOC-1")

    def test_replace_keeps_the_class_and_its_own_fields(self):
        class Own(oc_tools.Finding):
            def __new__(cls, where, message, hint=None, level="error", code=None):
                self = super().__new__(cls, where, message, hint, level)
                self.code = code
                return self

        warning = Own("a", "b", "c", code="x").replace(level="warning")
        self.assertIsInstance(warning, Own)
        self.assertEqual((warning.level, warning.code, warning.hint, str(warning)), ("warning", "x", "c", "a: b"))
        self.assertEqual(Own("a", "b").replace(message="d"), "a: d")

    def test_findings_count_print_and_json(self):
        findings = oc_tools.Findings()
        findings.add("a", "broken", "Fix it.")
        findings.add("b", "written", level="note")
        self.assertEqual((findings.count_of("error"), findings.count_of("note")), (1, 1))
        stream = io.StringIO()
        findings.print_text(stream)
        self.assertEqual(stream.getvalue(), "error: a: broken\n  hint: Fix it.\nnote: b: written\n")
        self.assertEqual([item["level"] for item in findings.as_json(levels=("note",))], ["note"])
        self.assertEqual(oc_tools.exit_code(findings), 1)
        self.assertEqual(oc_tools.exit_code(findings[1:]), 0)

    def test_the_findings_object_follows_the_schema(self):
        findings = [oc_tools.Finding("handbook.toml", "is wrong", "Fix it."), oc_tools.Finding("x", "ü", level="note")]
        text = oc_tools.findings_json("x-tool", "1.0.0", "check", Path("."), findings)
        self.assertTrue(text.endswith("}\n") and "ü" in text and text.startswith('{\n  "tool"'))
        data = json.loads(text)
        Draft202012Validator(FINDINGS_SCHEMA).validate(data)
        self.assertEqual((data["ok"], data["target"]), (False, "."))
        self.assertTrue(oc_tools.findings_object("x", "1.0.0", "check", ".", findings[1:])["ok"])


class CommandLineTest(unittest.TestCase):
    def test_the_parser_raises_a_usage_error(self):
        parser = oc_tools.ArgumentParser(prog="x.py")
        parser.add_argument("--n", type=int)
        with self.assertRaises(oc_tools.UsageError) as raised:
            parser.parse_args(["--n", "many"])
        self.assertEqual(raised.exception.where, "x.py")
        self.assertIn("invalid int value", str(raised.exception))
        error = oc_tools.UsageError("no folder", "Pass one.")
        self.assertEqual((error.message, error.hint, error.where), ("no folder", "Pass one.", None))


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_text_writes_lf_and_folders(self):
        oc_tools.write_text(self.root / "a/b.txt", "one\ntwo\n")
        self.assertEqual((self.root / "a/b.txt").read_bytes(), b"one\ntwo\n")

    def test_release_version_prefers_the_manifest(self):
        (self.root / "VERSION").write_text("1.2.3\n")
        self.assertEqual(oc_tools.release_version(self.root), "1.2.3")
        (self.root / "manifest.json").write_text('{"version": "2.0.0"}')
        self.assertEqual(oc_tools.release_version(self.root), "2.0.0")
        self.assertEqual(oc_tools.read_json(self.root / "manifest.json"), {"version": "2.0.0"})

    def test_gitattributes_keep_the_bytes_of_releases_and_licence_texts(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True).stdout
        git("init", "-q")
        (self.root / ".gitattributes").write_text(oc_tools.GITATTRIBUTES)
        for name in ("external/brand/LICENSES/OFL-1.1.txt", "dist/fonts/OFL-1.1.txt", "LICENSES/OFL-1.1.txt",
                     "src/fonts/OFL-1.1.txt", "notes.txt"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(b"text\r\n")
        git("add", ".")
        for name in git("ls-files").decode().split():
            if name.endswith(".txt"):
                self.assertEqual(git("show", f":{name}"), b"text\n" if name == "notes.txt" else b"text\r\n", name)

    def test_compare_trees(self):
        for folder, files in (("new", {"same": "x", "changed": "1", "only-new": ""}),
                              ("old", {"same": "x", "changed": "2", "sub/only-old": ""})):
            for rel, text in files.items():
                (self.root / folder / rel).parent.mkdir(parents=True, exist_ok=True)
                (self.root / folder / rel).write_text(text)
        differences = oc_tools.compare_trees(self.root / "new", self.root / "old")
        self.assertEqual(differences, (["only-new"], ["sub/only-old"], ["changed"]))
        self.assertEqual(differences.missing, ["only-new"])
        self.assertEqual(oc_tools.compare_trees(self.root / "new", self.root / "none").missing,
                         ["changed", "only-new", "same"])

    def test_compare_trees_follows_no_link_and_sees_a_lost_executable_bit(self):
        with tempfile.TemporaryDirectory() as tmp:
            want, have, outside = Path(tmp) / "want", Path(tmp) / "have", Path(tmp) / "outside"
            for folder in (want, have, outside):
                oc_tools.write_text(folder / "a/same", "same\n")
                oc_tools.write_text(folder / "hook", "#!/bin/sh\n")
            (want / "hook").chmod(0o755)
            self.assertEqual(oc_tools.compare_trees(want, have), ([], [], ["hook"]))
            (have / "hook").chmod(0o755)
            self.assertEqual(oc_tools.compare_trees(want, have), ([], [], []))
            (have / "a/same").unlink()
            (have / "a/same").symlink_to(outside / "a/same")
            (have / "folder").symlink_to(outside)
            (have / "dead").symlink_to(outside / "none")
            self.assertEqual(oc_tools.compare_trees(want, have), ([], ["dead", "folder"], ["a/same"]))

    def test_nothing_is_written_through_a_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, outside = Path(tmp) / "root", Path(tmp) / "outside"
            root.mkdir()
            outside.mkdir()
            oc_tools.write_new(root, "a/b.txt", "x\n")
            oc_tools.write_new(root, root / "run", "#!/bin/sh\n", executable=True)
            self.assertEqual((root / "a/b.txt").read_bytes(), b"x\n")
            self.assertTrue((root / "run").stat().st_mode & 0o100)
            with self.assertRaises(FileExistsError):
                oc_tools.write_new(root, "a/b.txt", "y\n")
            (root / "src").symlink_to(outside)
            (root / "dangling").symlink_to(outside / "new")
            with self.assertRaisesRegex(OSError, "src is a symbolic link"):
                oc_tools.write_new(root, "src/deep/c.txt", "x\n")
            with self.assertRaises(FileExistsError):
                oc_tools.write_new(root, "dangling", "x\n")
            self.assertEqual(list(outside.iterdir()), [])
            self.assertIsNone(oc_tools.link_below(root, root / "a/b.txt"))
            self.assertEqual(oc_tools.link_below(root, "src/x"), root / "src")
            for path in ("../outside/x", outside / "x", root / "../outside/x"):
                with self.assertRaises(ValueError):
                    oc_tools.link_below(root, path)
            link = Path(tmp) / "link"
            link.symlink_to(root)  # the folder the user names may be a link itself
            self.assertIsNone(oc_tools.link_below(link, link / "a/b.txt"))

    def test_replace_folder_leaves_the_old_release_when_it_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            fresh, out = Path(tmp) / "fresh", Path(tmp) / "below/dist"
            oc_tools.write_text(fresh / "sub/new", "new\n")
            oc_tools.replace_folder(fresh, out)
            self.assertEqual(oc_tools.compare_trees(fresh, out), ([], [], []))
            oc_tools.write_text(out / "old", "old\n")
            with mock.patch.object(oc_tools.shutil, "copytree", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    oc_tools.replace_folder(fresh, out)
            self.assertEqual((out / "old").read_text(), "old\n")
            rename = Path.rename

            def failing(path, target):
                if path.name == "new":
                    raise OSError("busy")
                return rename(path, target)

            with mock.patch.object(Path, "rename", failing), self.assertRaises(OSError):
                oc_tools.replace_folder(fresh, out)
            self.assertEqual((out / "old").read_text(), "old\n")

            def interrupted(path, target):
                if path.name == "new":
                    raise KeyboardInterrupt
                return rename(path, target)

            with mock.patch.object(Path, "rename", interrupted), self.assertRaises(KeyboardInterrupt):
                oc_tools.replace_folder(fresh, out)
            self.assertEqual((out / "old").read_text(), "old\n")

            def interrupted_after(path, target):
                rename(path, target)
                if path.name == "new":
                    raise KeyboardInterrupt

            with mock.patch.object(Path, "rename", interrupted_after), self.assertRaises(KeyboardInterrupt):
                oc_tools.replace_folder(fresh, out)
            self.assertEqual(oc_tools.compare_trees(fresh, out), ([], [], []))
            self.assertEqual([p.name for p in out.parent.iterdir()], ["dist"])
            oc_tools.write_text(out / "old", "old\n")
            oc_tools.write_text(out / "locked/file", "x\n")
            (out / "locked").chmod(0o555)
            oc_tools.replace_folder(fresh, out)
            self.assertFalse((out / "old").exists())
            self.assertEqual([p.name for p in out.parent.iterdir()], ["dist"])

    def test_holds_placeholder(self):
        path = self.root / "LICENSES/MIT.txt"
        self.assertFalse(oc_tools.holds_placeholder(path, "PLACEHOLDER"))
        oc_tools.write_text(path, "Text\nPLACEHOLDER of init\n")
        self.assertTrue(oc_tools.holds_placeholder(path, "PLACEHOLDER"))
        self.assertFalse(oc_tools.holds_placeholder(path, "PLACEHOLDER", at_start=True))


class TomlTest(unittest.TestCase):
    def test_values(self):
        self.assertEqual(oc_tools.toml_string('a "b"\n'), '"a \\"b\\"\\n"')
        self.assertEqual(oc_tools.toml_string("Bäckerei"), '"Bäckerei"')
        self.assertEqual(oc_tools.toml_string("Bäckerei", ascii=True), '"B\\u00e4ckerei"')
        for text in ("🎨 \x7f \x01 ü \\ \"", "\uffff", "\U0010ffff"):
            for ascii in (False, True):
                written = oc_tools.toml_string(text, ascii)
                self.assertEqual(tomllib.loads(f"x = {written}")["x"], text)
                self.assertTrue(not ascii or written.isascii())
        self.assertEqual(oc_tools.toml_value([True, 3, "x", ("y",)]), '[true, 3, "x", ["y"]]')
        self.assertEqual(oc_tools.toml_value([]), "[]")

    def test_reuse_toml(self):
        text = oc_tools.reuse_toml([
            oc_tools.reuse_annotation("**", "MIT", ["2026 Example Co", "2025 Ä"], precedence="closest"),
            oc_tools.reuse_annotation(["vendor/**"], "CC0-1.0", comment="vendor/ holds its own text.\nSecond line."),
        ], "Licences of this repository.")
        self.assertEqual(text, (
            "# Licences of this repository.\nversion = 1\n\n"
            '[[annotations]]\npath = "**"\nprecedence = "closest"\n'
            'SPDX-FileCopyrightText = ["2026 Example Co", "2025 Ä"]\nSPDX-License-Identifier = "MIT"\n\n'
            "# vendor/ holds its own text.\n# Second line.\n"
            '[[annotations]]\npath = ["vendor/**"]\nSPDX-License-Identifier = "CC0-1.0"\n'))
        self.assertEqual(tomllib.loads(text)["annotations"][0]["SPDX-FileCopyrightText"][1], "2025 Ä")
        self.assertEqual(oc_tools.reuse_toml([]), "version = 1\n")


class VersionTest(unittest.TestCase):
    def test_is_version(self):
        self.assertTrue(oc_tools.is_version("1.0.0-rc.1"))
        for wrong in ("1.0", "01.0.0", "1.0.0\n", "v1.0.0", None):
            self.assertFalse(oc_tools.is_version(wrong), wrong)

    def test_order_and_breaking(self):
        self.assertEqual(oc_tools.version_tuple("1.2.3-rc.1"), (1, 2, 3))
        self.assertIsNone(oc_tools.version_tuple("1.2"))
        self.assertLess(oc_tools.version_key("1.0.0-rc.1"), oc_tools.version_key("1.0.0"))
        self.assertLess(oc_tools.version_key("0.9.0"), oc_tools.version_key("0.10.0"))
        order = ["1.0.0-1", "1.0.0-2", "1.0.0-10", "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-rc.2", "1.0.0-rc.10", "1.0.0"]
        self.assertEqual(sorted(reversed(order), key=oc_tools.version_key), order)
        for wrong in ("1.0.0-01", "1.0.0-..", "1.0.0-", "1.0.0-rc.01", "1.0.0-a..b"):
            self.assertFalse(oc_tools.is_version(wrong), wrong)
        self.assertTrue(oc_tools.is_version("1.0.0-0a.x-y"))
        with self.assertRaises(ValueError):
            oc_tools.version_key("1.0")
        self.assertTrue(oc_tools.breaking("0.1.0", "0.2.0"))
        self.assertTrue(oc_tools.breaking("1.4.0", "2.0.0"))
        self.assertFalse(oc_tools.breaking("1.4.0", "1.5.0"))
        self.assertFalse(oc_tools.breaking("0.1.0", "0.1.1"))
        self.assertEqual((oc_tools.next_breaking("0.3.1"), oc_tools.next_breaking("2.3.1")), ("0.4.0", "3.0.0"))

    def test_changelog_section(self):
        text = "# Changelog\n\n## [Unreleased]\n\n## [1.1.0] - 2026-05-01\n\n### Added\n\n- x\n\n## [1.0.0]\n\n- y\n"
        self.assertEqual(oc_tools.changelog_section(text, "1.1.0"), "- 2026-05-01\n\n### Added\n\n- x\n\n")
        self.assertEqual(oc_tools.changelog_section(text, "1.0.0"), "\n- y\n")
        self.assertEqual(oc_tools.changelog_section("## 2.0.0\n", "2.0.0"), "")
        self.assertIsNone(oc_tools.changelog_section(text, "1.0"))
        self.assertIsNone(oc_tools.changelog_section(text, "1.1.0-rc.1"))
        text = "## [1.0.0](https://example.com/v1.0.0) (2026-05-01)\n\n```md\n## [0.9.0]\n```\n- x\n## 0.9.0\n- y\n"
        self.assertEqual(oc_tools.changelog_section(text, "1.0.0"), "(2026-05-01)\n\n```md\n## [0.9.0]\n```\n- x\n")
        self.assertEqual(oc_tools.changelog_section(text, "0.9.0"), "- y\n")
        text = "## 1.0.0\n- x\n  ```sh\n  never closed\n\n## 0.9.0\n- y\n"
        self.assertEqual(oc_tools.changelog_section(text + "## 0.8.0\n```\n## z\n```\n", "0.9.0"), "- y\n")
        self.assertEqual(oc_tools.changelog_section(text, "0.9.0"), "- y\n")


class LicenceTest(unittest.TestCase):
    def test_licences(self):
        self.assertTrue(oc_tools.LICENCE_ID.match("LicenseRef-Example-Co"))
        self.assertFalse(oc_tools.LICENCE_ID.match("MIT OR Apache-2.0"))
        self.assertTrue(oc_tools.own_terms("LicenseRef-x") and not oc_tools.own_terms("MIT"))
        self.assertEqual(oc_tools.spdx_url("MIT"), "https://spdx.org/licenses/MIT.html")


class ContrastTest(unittest.TestCase):
    def test_wcag_values(self):
        self.assertAlmostEqual(oc_tools.contrast_ratio((0, 0, 0), (1, 1, 1)), 21.0)
        self.assertEqual(oc_tools.contrast_ratio((0.2, 0.4, 0.6), (0.2, 0.4, 0.6)), 1.0)
        self.assertAlmostEqual(oc_tools.relative_luminance((1, 1, 1, 0.5, "#ffffff")), 1.0)
        grey = 0x76 / 255  # #767676 on white is the classic 4.54:1
        self.assertEqual(round(oc_tools.contrast_ratio((grey,) * 3, (1, 1, 1)), 2), 4.54)
        self.assertEqual(oc_tools.contrast_ratio((1, 1, 1), (0, 0, 0)), oc_tools.contrast_ratio((0, 0, 0), (1, 1, 1)))


if __name__ == "__main__":
    unittest.main()
