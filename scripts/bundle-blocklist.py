#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Bundle EasyList and EasyPrivacy into a built app as its default block list.

Downloads both lists, converts them with Chromium's ruleset_converter (the
code of install-blocklist.py) and writes the result into the app's framework,
where the browser's subresource filter component looks for a preinstalled
ruleset:

  <App>.app/Contents/Frameworks/<Product> Framework.framework/Versions/<v>/
      Libraries/Subresource Filter/Unindexed Rules/
          Filtering Rules   the converted rules (unindexed ruleset)
          LICENSE           the leading "!" comment lines of each list
          manifest.json     {"manifest_version": 2, "name": "Subresource Filter
                            Rules", "version": <version>, "ruleset_format": 1}

The folder is cleared and recreated each time. Run it before the app is
signed: the files are part of the signed bundle.

Cache: each list is kept in <cache>/<name>.txt (easylist.txt, easyprivacy.txt).
A download replaces the cached copy only if it looks like a filter list (first
line "[Adblock...", at least 1000 rules) and is at least half the size of the
cached copy; it is written to a temp file and renamed, so the cache always
holds a complete list. If a download fails or is rejected, the cached copy is
used with a warning on stderr. With no cached copy the build stops (exit 2).

Version: 9.<yyyymmdd>.<hhmm> (local time), the scheme install-blocklist.py uses,
so a newer build or a newer manual install wins. The browser itself downloads
nothing; the lists only come in through this script.

Usage: bundle-blocklist.py --app <App.app> --converter <path> --cache <dir>

Prints "rules_version=<v> bytes=<size of Filtering Rules>". Exit 0 on success,
2 on failure with "error: ..." on stderr.
"""

import argparse
import datetime
import http.client
import importlib.util
import os
import pathlib
import shutil
import sys
import tempfile
import urllib.error
import urllib.request

LISTS = [("easylist", "https://easylist.to/easylist/easylist.txt"),
         ("easyprivacy", "https://easylist.to/easylist/easyprivacy.txt")]
MIN_RULES = 1000
MAX_BYTES = 64 * 1024 * 1024  # the real lists are a few MB; stop a runaway download
RULES_DIR = pathlib.Path("Subresource Filter") / "Unindexed Rules"


def _load_install_blocklist():
    path = pathlib.Path(__file__).resolve().with_name("install-blocklist.py")
    spec = importlib.util.spec_from_file_location("install_blocklist", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_install = _load_install_blocklist()
BadInput = _install.BadInput


def looks_like_list(text):
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if not lines or not lines[0].startswith("[Adblock"):
        return False
    rules = sum(1 for line in lines if not line.startswith(("!", "[")))
    return rules >= MIN_RULES


def _download(url, timeout):
    request = urllib.request.Request(url, headers={"User-Agent": "LT-Browser-build"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(MAX_BYTES + 1)
            # read(amt) returns a short body silently when the connection drops
            # (only a plain read() raises IncompleteRead), so compare with the header.
            expected = response.headers.get("Content-Length")
            if expected and expected.isdigit() and len(data) != int(expected):
                raise BadInput(f"connection dropped after {len(data)} of {expected} bytes")
    except urllib.error.HTTPError as e:
        raise BadInput(f"HTTP {e.code}")
    except urllib.error.URLError as e:
        raise BadInput(str(e.reason))
    except (OSError, ValueError, http.client.HTTPException) as e:
        # timeouts, resets, malformed URLs, a connection dropped mid-body (IncompleteRead)
        raise BadInput(str(e) or type(e).__name__)
    if len(data) > MAX_BYTES:
        raise BadInput("answer is far larger than a filter list")
    return data


def _accept(data, cached):
    """Raise BadInput unless data is a sane replacement for the cached copy."""
    # The same checks as install-blocklist.py's read_list, so a download that
    # would fail there later never replaces the good cached copy.
    if b"\0" in data:
        raise BadInput("answer is not a text filter list (binary data)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadInput("answer is not a text filter list")
    if not looks_like_list(text):
        raise BadInput("answer does not look like a filter list")
    if cached is not None and len(data) * 2 < cached.stat().st_size:
        raise BadInput(f"size dropped from {cached.stat().st_size} to {len(data)} bytes, "
                       "under half")


def refresh(name, url, cache, timeout=60):
    """Update cache/<name>.txt from url. Returns (path, fresh); fresh is False
    when the cached copy was kept. BadInput if that is impossible."""
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{name}.txt"
    cached = path if path.is_file() else None
    try:
        data = _download(url, timeout)
        _accept(data, cached)
    except BadInput as e:
        if cached is None:
            raise BadInput(f"{name} download failed ({e}) and no cached copy")
        date = datetime.datetime.fromtimestamp(cached.stat().st_mtime).strftime("%Y-%m-%d")
        print(f"warning: {name} download failed ({e}); using cached copy from {date}",
              file=sys.stderr)
        return path, False
    fd, tmp = tempfile.mkstemp(prefix=f".{name}-", suffix=".tmp", dir=cache)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        pathlib.Path(tmp).unlink(missing_ok=True)
        raise
    return path, True


def framework_libraries(app):
    """The Libraries folder of the app's one framework, found by its real
    version folder, not through the Current symlink."""
    found = []
    for framework in sorted((app / "Contents" / "Frameworks").glob("*Framework.framework")):
        versions = framework / "Versions"
        if not versions.is_dir():
            continue
        for version in sorted(versions.iterdir()):
            libraries = version / "Libraries"
            if not version.is_symlink() and libraries.is_dir():
                found.append(libraries)
    if len(found) != 1:
        raise BadInput(f"{app}: expected one framework with a Libraries folder, found {len(found)}")
    return found[0]


def bundle(app, converter, cache, now=None, lists=LISTS):
    libraries = framework_libraries(app)  # fail on a wrong app before downloading
    paths = [refresh(name, url, cache)[0] for name, url in lists]
    texts = [(path, _install.read_list(path)) for path in paths]
    version = f"9.{(now or datetime.datetime.now()):%Y%m%d.%H%M}"

    # Convert next to the old folder and swap, so a failure leaves the old
    # bundle (if any) in place.
    rules = libraries / RULES_DIR
    rules.parent.mkdir(parents=True, exist_ok=True)
    staging = pathlib.Path(tempfile.mkdtemp(prefix=".bundle-", dir=rules.parent))
    try:
        size = _install.write_ruleset(staging, converter, texts, version)
        staging.chmod(0o755)  # mkdtemp makes it private; the app may be used by others
        shutil.rmtree(rules, ignore_errors=True)
        staging.rename(rules)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return version, size


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", required=True, type=pathlib.Path, help="the built <App>.app")
    parser.add_argument("--converter", required=True, type=pathlib.Path,
                        help="path to the built ruleset_converter")
    parser.add_argument("--cache", required=True, type=pathlib.Path,
                        help="folder that keeps the downloaded lists between builds")
    args = parser.parse_args(argv)
    try:
        version, size = bundle(args.app, args.converter, args.cache)
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"rules_version={version} bytes={size}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
