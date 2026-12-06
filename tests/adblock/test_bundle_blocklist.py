# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests for scripts/bundle-blocklist.py, run against the real ruleset_converter.

Lists are served from a local http.server on 127.0.0.1; nothing here touches
the internet. The converter path comes from BROWSERLT_RULESET_CONVERTER, else
the in-tree build output; the tests are skipped when it has not been built.
"""

import contextlib
import datetime
import functools
import http.server
import importlib.util
import io
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "bundle-blocklist.py"
CONVERTER = pathlib.Path(os.environ.get(
    "BROWSERLT_RULESET_CONVERTER",
    REPO / "third_party/ungoogled-chromium-macos/build/src/out/Default/ruleset_converter"))
MANIFEST = {"manifest_version": 2, "name": "Subresource Filter Rules",
            "version": "9.20261205.0907", "ruleset_format": 1}


def load_module():
    spec = importlib.util.spec_from_file_location("bundle_blocklist", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_list(rules, title="Fixture"):
    lines = ["[Adblock Plus 2.0]", f"! Title: {title}"]
    lines += [f"||ads{n}.example^" for n in range(rules)]
    return "\n".join(lines) + "\n"


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class BundleBlocklistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="browserlt-bundle-test-")
        self.tmp = pathlib.Path(self._tmp.name)
        self.web = self.tmp / "web"
        self.web.mkdir()
        self.cache = self.tmp / "cache"
        self.cache.mkdir()
        handler = functools.partial(QuietHandler, directory=str(self.web))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.dead = f"http://127.0.0.1:{closed_port()}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def serve(self, name, text):
        (self.web / f"{name}.txt").write_text(text)
        return f"{self.base}/{name}.txt"

    def cached(self, name, text):
        path = self.cache / f"{name}.txt"
        path.write_text(text)
        return path

    def test_fresh_download_is_cached(self):
        text = fixture_list(1200)
        url = self.serve("easylist", text)
        path, fresh = self.mod.refresh("easylist", url, self.cache)
        self.assertEqual((path, fresh), (self.cache / "easylist.txt", True))
        self.assertEqual(path.read_bytes(), text.encode())
        self.assertEqual([p.name for p in self.cache.iterdir()], ["easylist.txt"])

    def test_failed_download_uses_cache(self):
        text = fixture_list(1200)
        cached = self.cached("easylist", text)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            path, fresh = self.mod.refresh("easylist", self.dead + "/easylist.txt", self.cache)
        self.assertEqual((path, fresh), (cached, False))
        self.assertEqual(path.read_text(), text)
        self.assertIn("using cached copy", err.getvalue())
        self.assertIn("warning: easylist download failed", err.getvalue())

    def test_connection_dropped_mid_body_uses_cache(self):
        # The server promises more bytes than it sends and closes. What did
        # arrive is a plausible list (enough rules, over half the cached size),
        # so only the Content-Length check can reject it.
        text = fixture_list(1200)
        cached = self.cached("easylist", text)
        body = fixture_list(1100).encode()
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)

        def serve_short():
            conn, _ = listener.accept()
            with conn:
                conn.recv(4096)
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % (len(body) + 5000) + body)
        thread = threading.Thread(target=serve_short, daemon=True)
        thread.start()
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                path, fresh = self.mod.refresh(
                    "easylist", f"http://127.0.0.1:{listener.getsockname()[1]}/easylist.txt",
                    self.cache)
        finally:
            thread.join(5)
            listener.close()
        self.assertEqual((path, fresh), (cached, False))
        self.assertEqual(path.read_text(), text)
        self.assertIn("warning: easylist download failed (connection dropped", err.getvalue())
        self.assertIn("using cached copy", err.getvalue())
        self.assertEqual([p.name for p in self.cache.iterdir()], ["easylist.txt"])

    def test_no_cache_and_no_download_fails(self):
        with self.assertRaises(self.mod.BadInput) as ctx:
            self.mod.refresh("easylist", self.dead + "/easylist.txt", self.cache)
        self.assertIn("no cached copy", str(ctx.exception))
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_bad_download_keeps_cache(self):
        text = fixture_list(1200)
        cached = self.cached("easylist", text)
        for served in ("<html>error</html>", fixture_list(10)):
            with self.subTest(served=served[:20]):
                url = self.serve("easylist", served)
                with contextlib.redirect_stderr(io.StringIO()):
                    path, fresh = self.mod.refresh("easylist", url, self.cache)
                self.assertEqual((path, fresh), (cached, False))
                self.assertEqual(path.read_text(), text)
                self.assertEqual([p.name for p in self.cache.iterdir()], ["easylist.txt"])

    def test_bad_download_without_cache_fails(self):
        url = self.serve("easylist", "<html>error</html>")
        with self.assertRaises(self.mod.BadInput) as ctx:
            self.mod.refresh("easylist", url, self.cache)
        self.assertIn("no cached copy", str(ctx.exception))
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_download_with_nul_byte_keeps_cache(self):
        # Looks like a list and is big enough, but read_list would refuse it
        # later, so it must not replace the good cached copy.
        text = fixture_list(1200)
        cached = self.cached("easylist", text)
        url = self.serve("easylist", fixture_list(1200) + "\0")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            path, fresh = self.mod.refresh("easylist", url, self.cache)
        self.assertEqual((path, fresh), (cached, False))
        self.assertEqual(path.read_text(), text)
        self.assertIn("binary data", err.getvalue())
        self.assertEqual([p.name for p in self.cache.iterdir()], ["easylist.txt"])

    def test_much_smaller_download_keeps_cache(self):
        text = fixture_list(4000)
        cached = self.cached("easylist", text)
        url = self.serve("easylist", fixture_list(1500))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            path, fresh = self.mod.refresh("easylist", url, self.cache)
        self.assertEqual((path, fresh), (cached, False))
        self.assertEqual(path.read_text(), text)
        self.assertIn("size dropped from", err.getvalue())
        self.assertIn("using cached copy", err.getvalue())

    def test_looks_like_list(self):
        self.assertTrue(self.mod.looks_like_list(fixture_list(1000)))
        self.assertTrue(self.mod.looks_like_list("\n\n" + fixture_list(1000)))
        self.assertFalse(self.mod.looks_like_list(fixture_list(999)))
        self.assertFalse(self.mod.looks_like_list("<html>error</html>"))
        self.assertFalse(self.mod.looks_like_list(
            fixture_list(1200).replace("[Adblock Plus 2.0]\n", "")))
        self.assertFalse(self.mod.looks_like_list(""))

    def make_app(self):
        app = self.tmp / "X.app"
        libs = app / "Contents/Frameworks/X Framework.framework/Versions/1.2.3/Libraries"
        libs.mkdir(parents=True)
        (libs.parents[1] / "Current").symlink_to("1.2.3")
        return app, libs

    def test_framework_libraries(self):
        app, libs = self.make_app()
        self.assertEqual(self.mod.framework_libraries(app), libs)
        with self.assertRaises(self.mod.BadInput):
            self.mod.framework_libraries(self.tmp / "missing.app")
        # A second framework is ambiguous.
        other = app / "Contents/Frameworks/Y Framework.framework/Versions/4/Libraries"
        other.mkdir(parents=True)
        with self.assertRaises(self.mod.BadInput):
            self.mod.framework_libraries(app)

    def local_lists(self):
        return [("easylist", self.serve("easylist", fixture_list(1200))),
                ("easyprivacy", self.serve("easyprivacy", fixture_list(1100)))]

    @unittest.skipUnless(CONVERTER.is_file(), f"ruleset_converter not built at {CONVERTER}")
    def test_bundle_writes_three_files(self):
        app, libs = self.make_app()
        version, size = self.mod.bundle(
            app, CONVERTER, self.cache,
            now=datetime.datetime(2026, 12, 5, 9, 7), lists=self.local_lists())
        self.assertEqual(version, "9.20261205.0907")
        self.assertGreater(size, 0)
        rules = libs / "Subresource Filter" / "Unindexed Rules"
        self.assertEqual(sorted(p.name for p in rules.iterdir()),
                         ["Filtering Rules", "LICENSE", "manifest.json"])
        self.assertEqual((rules / "Filtering Rules").stat().st_size, size)
        self.assertEqual(rules.stat().st_mode & 0o755, 0o755)
        self.assertEqual(json.loads((rules / "manifest.json").read_text()), MANIFEST)
        self.assertIn("! Title: Fixture", (rules / "LICENSE").read_text())
        self.assertEqual(sorted(p.name for p in self.cache.iterdir()),
                         ["easylist.txt", "easyprivacy.txt"])

    @unittest.skipUnless(CONVERTER.is_file(), f"ruleset_converter not built at {CONVERTER}")
    def test_bundle_replaces_old_files(self):
        app, libs = self.make_app()
        rules = libs / "Subresource Filter" / "Unindexed Rules"
        rules.mkdir(parents=True)
        (rules / "old.txt").write_text("stale")
        self.mod.bundle(app, CONVERTER, self.cache,
                        now=datetime.datetime(2026, 12, 5, 9, 7), lists=self.local_lists())
        self.assertFalse((rules / "old.txt").exists())
        self.assertEqual(sorted(p.name for p in rules.iterdir()),
                         ["Filtering Rules", "LICENSE", "manifest.json"])

    @unittest.skipUnless(CONVERTER.is_file(), f"ruleset_converter not built at {CONVERTER}")
    def test_bundle_failure_leaves_old_files(self):
        # A list that cannot be fetched or cached stops the bundle before the
        # old rules are touched.
        app, libs = self.make_app()
        rules = libs / "Subresource Filter" / "Unindexed Rules"
        rules.mkdir(parents=True)
        (rules / "Filtering Rules").write_text("previous")
        with self.assertRaises(self.mod.BadInput):
            self.mod.bundle(app, CONVERTER, self.cache,
                            lists=[("easylist", self.dead + "/easylist.txt")])
        self.assertEqual((rules / "Filtering Rules").read_text(), "previous")

    @unittest.skipUnless(CONVERTER.is_file(), f"ruleset_converter not built at {CONVERTER}")
    def test_bundle_offline_with_valid_cache_succeeds(self):
        # Unreachable URLs and a populated, valid cache: the build still works.
        app, libs = self.make_app()
        self.cached("easylist", fixture_list(1200))
        self.cached("easyprivacy", fixture_list(1100))
        lists = [("easylist", self.dead + "/easylist.txt"),
                 ("easyprivacy", self.dead + "/easyprivacy.txt")]
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            version, size = self.mod.bundle(
                app, CONVERTER, self.cache,
                now=datetime.datetime(2026, 12, 5, 9, 7), lists=lists)
        self.assertEqual(version, "9.20261205.0907")
        self.assertGreater(size, 0)
        self.assertEqual(err.getvalue().count("using cached copy"), 2)
        rules = libs / "Subresource Filter" / "Unindexed Rules"
        self.assertEqual(sorted(p.name for p in rules.iterdir()),
                         ["Filtering Rules", "LICENSE", "manifest.json"])

    def test_bundle_converter_failure_leaves_old_files(self):
        # The lists download fine, but the converter then fails (a script that
        # exits non-zero, and a missing one): the swap never happens and the
        # previous bundle stays as it was, with no staging folder left behind.
        failing = self.tmp / "failing_converter"
        failing.write_text("#!/bin/sh\necho boom >&2\nexit 3\n")
        failing.chmod(0o755)
        app, libs = self.make_app()
        for converter in (failing, self.tmp / "no-such-converter"):
            with self.subTest(converter=converter.name):
                rules = libs / "Subresource Filter" / "Unindexed Rules"
                rules.mkdir(parents=True, exist_ok=True)
                (rules / "Filtering Rules").write_text("previous")
                (rules / "manifest.json").write_text("previous manifest")
                with self.assertRaises(self.mod.BadInput):
                    self.mod.bundle(app, converter, self.cache, lists=self.local_lists())
                self.assertEqual(sorted(p.name for p in rules.iterdir()),
                                 ["Filtering Rules", "manifest.json"])
                self.assertEqual((rules / "Filtering Rules").read_text(), "previous")
                self.assertEqual((rules / "manifest.json").read_text(), "previous manifest")
                self.assertEqual([p.name for p in rules.parent.iterdir()], ["Unindexed Rules"])

    def test_cli_exit_codes(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--app", str(self.tmp / "missing.app"),
             "--converter", str(CONVERTER), "--cache", str(self.cache)],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)


if __name__ == "__main__":
    unittest.main()
