#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Install local filter lists (EasyList-style text) as BrowserLT's block list.

Converts the lists with Chromium's ruleset_converter and puts the result where
the browser's subresource filter component looks for it:

  <profile>/Subresource Filter/Unindexed Rules/<version>/
      Filtering Rules   the converted rules (unindexed ruleset)
      LICENSE           the leading "!" comment lines of each list
      manifest.json     {"manifest_version": 2, "name": "Subresource Filter
                        Rules", "version": <version>, "ruleset_format": 1}

<profile> is the browser's --user-data-dir. The browser picks the highest
version folder at its next start, indexes it and deletes the older folders.

The app ships its own list (scripts/bundle-blocklist.py, run by the build). A
manual install wins only until the next build's newer bundled version: then the
browser indexes that one and deletes the older profile folder.

Version: 9.<yyyymmdd>.<hhmm> (local time). If that is not higher than a
version already installed in the profile or recorded in its Local State (two
installs in the same minute), the last part of the highest one is raised by
one, so a newer install always wins.

Usage: install-blocklist.py --profile <dir> --converter <path> <list.txt>...

Prints "rules_version=<v> bytes=<size of Filtering Rules>". Exit 0 on success,
2 on bad input with a one-line reason on stderr.
"""

import argparse
import datetime
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

RULES_DIR = pathlib.Path("Subresource Filter") / "Unindexed Rules"


class BadInput(Exception):
    pass


def parse_version(text):
    """Version string -> tuple of ints, or None (as base::Version would reject)."""
    parts = text.split(".")
    if not parts or not all(p.isdigit() and p.isascii() for p in parts):
        return None
    if len(parts[0]) > 1 and parts[0].startswith("0"):
        return None
    return tuple(int(p) for p in parts)


def installed_versions(profile):
    found = []
    rules = profile / RULES_DIR
    if rules.is_dir():
        found += [v for v in (parse_version(p.name) for p in rules.iterdir() if p.is_dir()) if v]
    try:
        state = json.loads((profile / "Local State").read_text())
        v = parse_version(state["subresource_filter"]["ruleset_version"]["content"])
        if v:
            found.append(v)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return found


def next_version(profile, now):
    candidate = (9, int(now.strftime("%Y%m%d")), int(now.strftime("%H%M")))
    highest = max(installed_versions(profile), default=None)
    if highest is not None and candidate <= highest:
        candidate = highest[:-1] + (highest[-1] + 1,)
    if len(candidate) == 3:
        return f"{candidate[0]}.{candidate[1]}.{candidate[2]:04d}"
    return ".".join(map(str, candidate))


def read_list(path):
    try:
        data = path.read_bytes()
    except OSError as e:
        raise BadInput(f"{path}: cannot read ({e.strerror})")
    if b"\0" in data:
        raise BadInput(f"{path}: not a text filter list (binary data)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadInput(f"{path}: not a text filter list (not UTF-8)")
    return text


def licence_text(lists):
    out = []
    for path, text in lists:
        out.append(f"Source list: {path.name}")
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("["):  # e.g. "[Adblock Plus 2.0]"
                continue
            if not line.startswith("!"):
                break  # the first rule ends the header
            out.append(line)
        out.append("")
    return "\n".join(out)


def check_inputs(converter, lists):
    if not any(line.strip() and not line.lstrip().startswith(("!", "["))
               for _, text in lists for line in text.splitlines()):
        raise BadInput("no rules in the given lists")
    if not converter.is_file():
        raise BadInput(f"{converter}: ruleset_converter not found")


def write_ruleset(dest, converter, lists, version):
    """Write Filtering Rules, LICENSE and manifest.json into the existing dir
    dest from lists, a list of (path, text). Returns the size of Filtering Rules.
    Shared with bundle-blocklist.py."""
    check_inputs(converter, lists)
    # The converter splits --input_files on commas; use safe names.
    with tempfile.TemporaryDirectory(prefix="browserlt-convert-") as scratch:
        inputs = []
        for i, (_, text) in enumerate(lists):
            inputs.append(pathlib.Path(scratch) / f"input-{i}.txt")
            inputs[-1].write_text(text)
        out = dest / "Filtering Rules"
        result = subprocess.run(
            [str(converter), "--input_format=filter-list", "--output_format=unindexed-ruleset",
             "--input_files=" + ",".join(map(str, inputs)), f"--output_file={out}"],
            capture_output=True, text=True, errors="replace")
    if result.returncode != 0:
        last = (result.stderr.strip().splitlines() or ["no message"])[-1]
        raise BadInput(f"ruleset_converter failed (exit {result.returncode}): {last}")
    size = out.stat().st_size if out.exists() else 0
    if size == 0:
        raise BadInput("no rules the converter could use in the given lists")
    (dest / "LICENSE").write_text(licence_text(lists))
    (dest / "manifest.json").write_text(json.dumps({
        "manifest_version": 2, "name": "Subresource Filter Rules",
        "version": version, "ruleset_format": 1}))
    return size


def install(profile, converter, list_paths, now=None):
    lists = [(p, read_list(p)) for p in list_paths]
    check_inputs(converter, lists)

    rules = profile / RULES_DIR
    rules.mkdir(parents=True, exist_ok=True)
    # A name that is not a version, so the browser ignores it if left behind.
    staging = pathlib.Path(tempfile.mkdtemp(prefix=".install-", dir=rules))
    try:
        version = next_version(profile, now or datetime.datetime.now())
        size = write_ruleset(staging, converter, lists, version)
        staging.rename(rules / version)
        return version, size
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", required=True, type=pathlib.Path,
                        help="the browser's --user-data-dir")
    parser.add_argument("--converter", required=True, type=pathlib.Path,
                        help="path to the built ruleset_converter")
    parser.add_argument("lists", nargs="+", type=pathlib.Path, help="filter list files")
    args = parser.parse_args(argv)
    try:
        version, size = install(args.profile, args.converter, args.lists)
    except BadInput as e:
        print(f"install-blocklist: {e}", file=sys.stderr)
        return 2
    print(f"rules_version={version} bytes={size}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
