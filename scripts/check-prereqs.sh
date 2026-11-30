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
else
  # Both of these stopped the first build attempts on the dev Mac.
  if ! xcodebuild -checkFirstLaunchStatus >/dev/null 2>&1; then
    missing "Xcode first-launch setup (sudo xcodebuild -runFirstLaunch)"
  fi
  if ! xcrun metal --version >/dev/null 2>&1; then
    missing "Metal toolchain (xcodebuild -downloadComponent MetalToolchain)"
  fi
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

# Python: the build calls plain `python3` from PATH (build.sh:66-69, shebang of
# retrieve_and_unpack_resource.py:1 and of the ungoogled-chromium utils), never a
# specific python3.13. README.md:75 says 3.13 or earlier is required for
# depot_tools; the lower bound 3.9 is ours (the files state none).
# Both the version and the pip modules (README step 2) are tested on that same
# `python3`. See docs/phase0/build-notes.md, "Python version".
PY_HINT="brew install python@3.13 (if absent) and put /opt/homebrew/opt/python@3.13/libexec/bin first on PATH"
if ! command -v python3 >/dev/null 2>&1; then
  missing "Python 3.9-3.13 as python3 (python3 not found; $PY_HINT)"
else
  py_found="$(python3 -c 'import platform; print(platform.python_version())' 2>/dev/null)"
  if ! python3 -c 'import sys; sys.exit(0 if (3, 9) <= sys.version_info[:2] <= (3, 13) else 1)' >/dev/null 2>&1; then
    missing "Python 3.9-3.13 as python3 (found ${py_found:-unknown} at $(command -v python3); $PY_HINT)"
  elif ! python3 -c 'import socks, httplib2' >/dev/null 2>&1; then
    # Only reported once the interpreter itself is right, so pip3 targets it.
    missing "PySocks and httplib2 for $(command -v python3) (pip3 install PySocks httplib2)"
  fi
fi

# Tools named by README steps 1-8. Where the binary name differs from the
# Homebrew package name, the binary is what is checked.
need() { # need <binary> <package that provides it>
  command -v "$1" >/dev/null 2>&1 || missing "$1 (brew install $2)"
}
need brew "Homebrew, https://brew.sh"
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

# Not checked, no binary to test: readline and `brew unlink binutils`.

exit "$failures"
