import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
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
        self.assertIn("executable is missing", "\n".join(oc_release.verify(self.dist)))
        self.build()
        (self.dist / "SHA256SUMS").write_text("0  hook\n")
        self.assertEqual(oc_release.verify(self.dist), ["SHA256SUMS: does not match the files of the release"])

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


if __name__ == "__main__":
    unittest.main()
