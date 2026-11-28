#!/usr/bin/env bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Builds BrowserLT for macOS (Apple Silicon) on top of a source tree that the
# pinned ungoogled-chromium-macos submodule has already prepared.
#
# Stages, each skipped when already done, so an interrupted run resumes:
#   1. prerequisites
#   2. apply the BrowserLT patch series (once; marker in build/)
#   3. compile with a fixed job count and a memory guard
#   4. sign locally (plain ad-hoc) and copy the app to build/
#
# It never calls the submodule's build.sh, because that deletes out/ on every
# run. Preparing the source tree for the first time is still done with:
#   cd third_party/ungoogled-chromium-macos
#   MACOS_AD_HOC_SIGNING=1 ./build.sh -s "$SDK" arm64
# (see docs/phase0/build-notes.md).
#
# Environment:
#   JOBS  parallel compile jobs (default 12; 20 exhausted 48 GB on the dev Mac)
#   SDK   macOS SDK to build against (default: Command Line Tools 26.5 SDK)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SUB="$ROOT/third_party/ungoogled-chromium-macos"
SRC="$SUB/build/src"
OUT="$SRC/out/Default"
JOBS="${JOBS:-12}"
SDK="${SDK:-/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk}"
MARKER="$ROOT/build/.browserlt-patched"
LOG="$ROOT/build/browserlt-build.log"

export PATH="$ROOT/build/venv/bin:$PATH"
export SDKROOT="$SDK"

say() { printf '==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# 1. Prerequisites
"$ROOT/scripts/check-prereqs.sh" || die "prerequisites missing (see above)"
[[ -f "$SDK/SDKSettings.json" ]] || die "macOS SDK not found at $SDK"
[[ -f "$OUT/build.ninja" && -x "$OUT/gn" ]] ||
  die "source tree not prepared at $SRC; run the submodule's build.sh once first (see the header of this script)"

mkdir -p "$ROOT/build"

# 2. BrowserLT patches, applied once. The marker records the series content,
# so a changed series is reported instead of being applied on top of itself.
series_sum="$(cd "$ROOT/patches" && cat series $(grep -v '^[[:space:]]*\(#\|$\)' series) | shasum -a 256 | cut -d' ' -f1)"
if [[ -f "$MARKER" ]]; then
  if [[ "$(cat "$MARKER")" != "$series_sum" ]]; then
    die "patches/ changed since they were applied to $SRC. Reverse the old patches or re-prepare the source tree, then delete $MARKER."
  fi
  say "BrowserLT patches already applied"
else
  while IFS= read -r p; do
    [[ -z "$p" || "$p" == \#* ]] && continue
    if (cd "$SRC" && patch -p1 --dry-run -R -s -f < "$ROOT/patches/$p" >/dev/null 2>&1); then
      say "already in tree: $p"
    else
      say "applying: $p"
      (cd "$SRC" && patch -p1 -s --no-backup-if-mismatch < "$ROOT/patches/$p") || die "patch failed: $p"
    fi
  done < "$ROOT/patches/series"
  printf '%s\n' "$series_sum" > "$MARKER"
fi

# 3. Compile, with a guard that stops ninja before memory runs out.
guard() {
  local h1=100 h2=100 h3=100 h4=100 h5=100 f drop
  while pgrep -x ninja >/dev/null; do
    f="$(memory_pressure 2>/dev/null | awk -F': ' '/free percentage/ {gsub("%","",$2); print $2}')"
    [[ -z "$f" ]] && f=100
    drop=$((h5 - f))
    if (( f < 20 )) || { (( drop >= 12 )) && (( f < 50 )); }; then
      printf '==> memory guard: %s%% free (fell %s points in 5 s); stopping the compile\n' "$f" "$drop" | tee -a "$LOG" >&2
      pkill -INT -x ninja || true
      return
    fi
    h5=$h4; h4=$h3; h3=$h2; h2=$h1; h1=$f
    sleep 1
  done
}

say "compiling with $JOBS jobs (log: $LOG)"
printf 'BUILD START %s jobs=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$JOBS" >> "$LOG"
( sleep 3; guard ) &
guard_pid=$!
set +e
(cd "$SRC" && caffeinate -i -s nice -n 10 ninja -j "$JOBS" -C out/Default chrome chromedriver) >> "$LOG" 2>&1
rc=$?
set -e
kill "$guard_pid" 2>/dev/null || true
printf 'NINJA END %s rc=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$rc" >> "$LOG"
(( rc == 0 )) || die "compile stopped with exit code $rc (re-run this script to resume; lower JOBS if the memory guard stopped it)"

# 4. Sign locally and copy out. The product name comes from the BRANDING file.
product="$(sed -n 's/^PRODUCT_FULLNAME=//p' "$SRC/chrome/app/theme/chromium/BRANDING")"
app="$OUT/$product.app"
[[ -d "$app" ]] || die "built app not found at $app"
xattr -cs "$app"
codesign --force --deep --sign - "$app" >/dev/null 2>&1 || die "codesign failed"
codesign --verify --deep --strict "$app" || die "signature does not verify"

dest="$ROOT/build/$product.app"
rm -rf "$dest"
cp -R "$app" "$dest"
say "done"
printf '%s\n' "$dest"
