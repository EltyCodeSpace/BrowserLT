# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for scripts/install-blocklist.py, run against the real ruleset_converter.

The converter path comes from BROWSERLT_RULESET_CONVERTER, else the in-tree
build output; the tests are skipped when it has not been built.
"""

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "install-blocklist.py"
CONVERTER = pathlib.Path(os.environ.get(
    "BROWSERLT_RULESET_CONVERTER",
    REPO / "third_party/ungoogled-chromium-macos/build/src/out/Default/ruleset_converter"))
RULES = pathlib.Path("Subresource Filter") / "Unindexed Rules"
THREE_LINES = "[Adblock Plus 2.0]\n! BrowserLT test list\n||example.org^\n"
# A complete 1x1 PNG.
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def version_tuple(v):
    return tuple(int(p) for p in v.split("."))


@unittest.skipUnless(CONVERTER.is_file(), f"ruleset_converter not built at {CONVERTER}")
class InstallBlocklistTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="browserlt-blocklist-test-")
        self.tmp = pathlib.Path(self._tmp.name)
        self.profile = self.tmp / "profile"

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, data):
        path = self.tmp / name
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data)
        return path

    def install(self, *lists):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--profile", str(self.profile),
             "--converter", str(CONVERTER), *map(str, lists)],
            capture_output=True, text=True, timeout=120)

    def printed_version(self, result):
        m = re.fullmatch(r"rules_version=(\S+) bytes=(\d+)\n", result.stdout)
        self.assertIsNotNone(m, result.stdout)
        return m.group(1), int(m.group(2))

    def test_empty_list_rejected(self):
        result = self.install(self.write("empty.txt", ""))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("no rules", result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        self.assertFalse((self.profile / RULES).exists())

    def test_not_a_list_rejected(self):
        result = self.install(self.write("image.png", PNG))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("not a text filter list", result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        self.assertFalse((self.profile / RULES).exists())

    def test_installs_layout(self):
        result = self.install(self.write("list.txt", THREE_LINES))
        self.assertEqual(result.returncode, 0, result.stderr)
        version, size = self.printed_version(result)
        self.assertRegex(version, r"^9\.\d{8}\.\d{4,}$")
        folder = self.profile / RULES / version
        self.assertTrue(folder.is_dir())
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["Filtering Rules", "LICENSE", "manifest.json"])
        self.assertEqual((folder / "Filtering Rules").stat().st_size, size)
        self.assertGreater(size, 0)
        self.assertEqual(json.loads((folder / "manifest.json").read_text()), {
            "manifest_version": 2, "name": "Subresource Filter Rules",
            "version": version, "ruleset_format": 1})

    def test_newer_version_wins(self):
        first = self.install(self.write("a.txt", THREE_LINES))
        second = self.install(self.write("b.txt", THREE_LINES + "||example.net^\n"))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        v1, _ = self.printed_version(first)
        v2, _ = self.printed_version(second)
        self.assertGreater(version_tuple(v2), version_tuple(v1))
        # The browser picks the highest version folder; the new one must be it.
        installed = [p.name for p in (self.profile / RULES).iterdir()]
        self.assertEqual(max(installed, key=version_tuple), v2)


if __name__ == "__main__":
    unittest.main()
