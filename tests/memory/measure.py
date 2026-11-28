# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Measure the memory a browser uses with the 20 fixed sites open.

Usage: python3 measure.py <app_bundle> [--idle 300]
Starts the bundle's main binary with a fresh temporary profile and the sites
in sites.txt, waits --idle seconds, sums the RSS of every process inside the
bundle and prints `total_mb=<n> processes=<n>`. Exit 2 on refusal or error.
"""

import argparse
import plistlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SITES_FILE = Path(__file__).with_name("sites.txt")
SITE_COUNT = 20


def read_sites(text):
    urls = [l.strip() for l in text.splitlines()]
    urls = [u for u in urls if u and not u.startswith("#")]
    if len(urls) != SITE_COUNT:
        raise ValueError(f"expected {SITE_COUNT} URLs, found {len(urls)}")
    return urls


def _in_bundle(command, bundle_path):
    bundle = bundle_path.rstrip("/")
    return command == bundle or command.startswith(bundle + "/")


def sum_rss_kb(ps_output, bundle_path):
    """Return (total_kb, process_count) for processes inside the bundle."""
    total = count = 0
    for line in ps_output.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not (parts[0].isdigit() and parts[1].isdigit()):
            continue  # header or malformed line
        if _in_bundle(parts[2].strip(), bundle_path):
            total += int(parts[1])
            count += 1
    return total, count


def format_result(total_kb, count):
    return f"total_mb={(total_kb + 512) // 1024} processes={count}"


def measurement_is_valid(exited, process_count):
    """A data point counts only if the launched browser is still running."""
    return not exited and process_count > 0


def _ps():
    return subprocess.run(["ps", "-axo", "pid=,rss=,comm="],
                          capture_output=True, text=True, check=True).stdout


def _main_binary(bundle):
    with open(Path(bundle) / "Contents" / "Info.plist", "rb") as f:
        name = plistlib.load(f)["CFBundleExecutable"]
    return Path(bundle) / "Contents" / "MacOS" / name


def _stop(proc):
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _raise_interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("app_bundle")
    ap.add_argument("--idle", type=int, default=300, help="seconds to wait")
    args = ap.parse_args(argv)
    bundle = str(Path(args.app_bundle).resolve())

    try:
        urls = read_sites(SITES_FILE.read_text())
        binary = _main_binary(bundle)
        if sum_rss_kb(_ps(), bundle)[1]:
            print(f"error: {bundle} is already running; quit it first",
                  file=sys.stderr)
            return 2
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    signal.signal(signal.SIGTERM, _raise_interrupt)  # still clean up on kill
    profile = None
    proc = None
    try:
        profile = tempfile.mkdtemp(prefix="browserlt-mem-")
        proc = subprocess.Popen(
            [
                str(binary),
                f"--user-data-dir={profile}",
                "--no-first-run",
                # Without this the first start blocks on a macOS keychain
                # prompt ("... Safe Storage") that nobody is there to answer.
                "--use-mock-keychain",
                *urls,
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(args.idle)
        total_kb, count = sum_rss_kb(_ps(), bundle)
        if not measurement_is_valid(proc.poll() is not None, count):
            print("error: the browser exited early or no process was found; "
                  "this is not a valid measurement", file=sys.stderr)
            return 2
        print(format_result(total_kb, count))
        return 0
    except KeyboardInterrupt:
        return 130
    finally:
        try:
            if proc is not None:
                _stop(proc)
        finally:
            if profile is not None:
                shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
