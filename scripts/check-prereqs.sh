#!/usr/bin/env bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Checks that this Mac is ready for the ungoogled-chromium-macos build.
# One "MISSING: ..." line per failed check. Exit code = number of failures
# (0 = ready, and nothing is printed). Read-only: installs nothing.
#
# The tool list comes from the dependency steps in the submodule README
# (README.md lines 75-82 at tag 157.0.8103.78); see docs/phase0/build-notes.md.
set -u

# Resolve the repo root from this script's own location, not the caller's cwd.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MIN_FREE_GB=100

failures=0
missing() {
  echo "MISSING: $*"
  failures=$((failures + 1))
}

# Full Xcode: Command Line Tools alone make `xcodebuild -version` fail.
if ! xcodebuild -version >/dev/null 2>&1; then
  missing "full Xcode (xcodebuild -version fails; Command Line Tools alone are not enough)"
fi

# Free space on the volume that holds the repo (the build lands under third_party/).
avail_kb="$(df -Pk "$ROOT" 2>/dev/null | awk 'NR==2 {print $4}')"
case "$avail_kb" in
  '' | *[!0-9]*) missing "free disk space: could not read it from df for $ROOT" ;;
  *)
    if [ "$avail_kb" -lt $((MIN_FREE_GB * 1024 * 1024)) ]; then
      missing "at least ${MIN_FREE_GB} GB free on the repo volume (have $((avail_kb / 1024 / 1024)) GB)"
    fi
    ;;
esac

# Python 3.9 or newer, plus the two pip packages from README step 2.
if ! command -v python3 >/dev/null 2>&1; then
  missing "python3 (3.9 or newer)"
else
  if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
    missing "python3 3.9 or newer (found $(python3 -c 'import platform; print(platform.python_version())' 2>/dev/null))"
  fi
  if ! python3 -c 'import socks, httplib2' >/dev/null 2>&1; then
    missing "python3 modules PySocks and httplib2 (pip3 install PySocks httplib2)"
  fi
fi

# Tools named by README steps 1-8. Where the binary name differs from the
# Homebrew package name, the binary is what is checked.
need() { # need <binary> <package that provides it>
  command -v "$1" >/dev/null 2>&1 || missing "$1 (brew install $2)"
}
need brew "Homebrew, https://brew.sh"
need python3.13 "python@3.13"
need ninja ninja
need greadlink coreutils
need node node
need npm node
need tsc typescript
# build.sh line 95 calls this exact path, so PATH alone is not enough.
if [ ! -x /opt/homebrew/bin/esbuild ]; then
  missing "/opt/homebrew/bin/esbuild (brew install esbuild; build.sh hardcodes this path)"
fi

# Not in the README, but retrieve_and_unpack_resource.py stops without it
# (build-notes.md, section "Things the README does not say").
need go go

# Not checked, no binary to test: readline, the Metal toolchain
# (xcodebuild -downloadComponent MetalToolchain), and `brew unlink binutils`.

exit "$failures"
