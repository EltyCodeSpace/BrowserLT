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
#   2. apply the BrowserLT patch series (each patch checked against the tree)
#      rename Chromium in the interface strings, and copy in our icons
#   3. compile with a fixed job count and a memory guard
#   4. sign locally and copy the app to build/
#
# It never calls the submodule's build.sh, because that deletes out/ on every
# run. Preparing the source tree for the first time is still done with:
#   cd third_party/ungoogled-chromium-macos
#   MACOS_AD_HOC_SIGNING=1 ./build.sh -s "$SDK" arm64
# (see docs/phase0/build-notes.md).
#
# Environment:
#   JOBS  parallel compile jobs (default 12; 20 exhausted 48 GB on the dev Mac)
#   SIGN_IDENTITY  name of the code-signing certificate to sign with (default
#         "LT Browser Dev"). When the keychain has no such certificate the app
#         is signed ad-hoc, as before.
#   SDK   macOS SDK for the Rust bindgen step (default: Command Line Tools
#         26.5 SDK). It must be the SDK the tree was prepared with: GN uses
#         the out/Default/sdk symlink created at preparation time.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SUB="$ROOT/third_party/ungoogled-chromium-macos"
SRC="$SUB/build/src"
OUT="$SRC/out/Default"
JOBS="${JOBS:-12}"
SDK="${SDK:-/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk}"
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

# 2. BrowserLT patches. Every run checks every patch against the tree itself
# (no marker file: a marker outside the tree goes stale when the tree is
# re-prepared). A patch must either reverse cleanly (already applied) or apply
# forward cleanly; anything else stops the build. `-N -f` keeps Apple's patch
# from guessing "reversed?" and silently undoing a half-applied patch. `-F0`
# allows no fuzz, so a hunk whose context changed upstream fails instead of
# landing in the wrong place. Ctrl-C is ignored while a patch is written.
while IFS= read -r p || [[ -n "$p" ]]; do
  p="${p#"${p%%[![:space:]]*}"}"   # trim leading whitespace
  [[ -z "$p" || "$p" == \#* ]] && continue
  f="$ROOT/patches/$p"
  [[ -f "$f" ]] || die "patch listed in patches/series not found: $p"
  if (cd "$SRC" && patch -p1 -F0 -R -f -s --dry-run < "$f" >/dev/null 2>&1); then
    say "already in tree: $p"
  elif (cd "$SRC" && patch -p1 -F0 -N -f -s --dry-run < "$f" >/dev/null 2>&1); then
    say "applying: $p"
    (trap '' INT; cd "$SRC" && patch -p1 -F0 -N -f -s -V none < "$f") || die "patch failed while applying: $p"
  else
    die "patch neither applied nor applicable (tree is half-patched or upstream changed): $p"
  fi
done < "$ROOT/patches/series"

# Interface strings: rewritten in the tree, not patched (about 700 strings and
# their translations). Prints changed=0 when the tree is already rebranded.
python3 "$ROOT/scripts/rebrand_strings.py" "$SRC" || die "renaming the interface strings failed"

# Icons: images cannot go in a patch, so they live in branding/icon (made by
# scripts/make-icon.py) and are copied over Chromium's. Only changed files are
# copied, so ninja does not rebuild for nothing.
ICON="$ROOT/branding/icon"
THEME="$SRC/chrome/app/theme"
while read -r from to; do
  [[ -f "$ICON/$from" ]] || die "icon file missing: branding/icon/$from (run scripts/make-icon.py)"
  cmp -s "$ICON/$from" "$THEME/$to" || cp "$ICON/$from" "$THEME/$to"
done <<'ICONS'
app.icns     chromium/mac/app.icns
Assets.car   chromium/mac/Assets.car
logo_16.png  chromium/product_logo_16.png
logo_24.png  chromium/product_logo_24.png
logo_48.png  chromium/product_logo_48.png
logo_64.png  chromium/product_logo_64.png
logo_128.png chromium/product_logo_128.png
logo_256.png chromium/product_logo_256.png
logo_16.png  default_100_percent/chromium/product_logo_16.png
logo_32.png  default_100_percent/chromium/product_logo_32.png
logo_32.png  default_200_percent/chromium/product_logo_16.png
logo_64.png  default_200_percent/chromium/product_logo_32.png
ICONS

# 3. Compile, with a guard that stops ninja before memory runs out.
# Only this build's ninja is watched and stopped, never another one on the
# machine: it is matched by its full command line.
NINJA_MATCH="ninja -j $JOBS -C out/Default chrome chromedriver ruleset_converter"
command -v memory_pressure >/dev/null || die "memory_pressure not found; refusing to compile without the memory guard"

guard() {
  local h1="" h2="" h3="" h4="" h5="" f drop
  while pgrep -f "$NINJA_MATCH" >/dev/null; do
    f="$(memory_pressure 2>/dev/null | awk -F': ' '/free percentage/ {print $2}')"
    f="${f%%[!0-9]*}"                # integer part only
    if [[ -z "$f" ]]; then
      printf '==> memory guard: memory_pressure gave no reading; stopping the compile\n' | tee -a "$LOG" >&2
      pkill -INT -f "$NINJA_MATCH" || true
      return
    fi
    # Start the history at the first reading, so a machine that is already
    # below 50% free does not look like a sudden drop.
    [[ -z "$h5" ]] && { h1=$f; h2=$f; h3=$f; h4=$f; h5=$f; }
    drop=$((h5 - f))
    if (( f < 20 )) || { (( drop >= 12 )) && (( f < 50 )); }; then
      printf '==> memory guard: %s%% free (fell %s points in 5 s); stopping the compile\n' "$f" "$drop" | tee -a "$LOG" >&2
      pkill -INT -f "$NINJA_MATCH" || true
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
trap 'kill "$guard_pid" 2>/dev/null || true' EXIT
set +e
(cd "$SRC" && caffeinate -i -s nice -n 10 ninja -j "$JOBS" -C out/Default chrome chromedriver ruleset_converter) >> "$LOG" 2>&1
rc=$?
set -e
kill "$guard_pid" 2>/dev/null || true
wait "$guard_pid" 2>/dev/null || true
printf 'NINJA END %s rc=%s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$rc" >> "$LOG"
(( rc == 0 )) || die "compile stopped with exit code $rc (re-run this script to resume; lower JOBS if the memory guard stopped it)"

# 4. Sign locally and copy out. The product name comes from the BRANDING file.
product="$(sed -n 's/^PRODUCT_FULLNAME=//p' "$SRC/chrome/app/theme/chromium/BRANDING")"
app="$OUT/$product.app"
[[ -d "$app" ]] || die "built app not found at $app"
xattr -cs "$app"
# An ad-hoc signature identifies the app by its exact bytes, so to macOS every
# build is another app: the keychain asks again for "BrowserLT Safe Storage"
# after each one. Signed with one certificate the app stays the same app. A
# self-signed one is enough (Keychain Access > Certificate Assistant > Create
# a Certificate: name "LT Browser Dev", Self-Signed Root, Code Signing).
SIGN_IDENTITY="${SIGN_IDENTITY:-LT Browser Dev}"
sign_app() {
  if security find-identity -p codesigning 2>/dev/null | grep -qF "\"$SIGN_IDENTITY\""; then
    echo "==> signing $(basename "$1") with certificate: $SIGN_IDENTITY"
    codesign --force --deep --sign "$SIGN_IDENTITY" "$1" >/dev/null 2>&1 || die "codesign with \"$SIGN_IDENTITY\" failed"
  else
    echo "==> signing $(basename "$1") ad-hoc (no certificate named \"$SIGN_IDENTITY\" in the keychain)"
    codesign --force --deep --sign - "$1" >/dev/null 2>&1 || die "codesign failed"
  fi
  codesign --verify --deep --strict "$1" || die "signature of $1 does not verify"
}

# Ship the block list: EasyList and EasyPrivacy converted into the framework's
# preinstalled-component folder, before signing so the files are part of the
# signature. The lists are cached under build/, so an offline build reuses them.
say "bundling the block list"
python3 "$ROOT/scripts/bundle-blocklist.py" --app "$app" --converter "$SRC/out/Default/ruleset_converter" --cache "$ROOT/build/blocklist-cache" || die "could not bundle the block list"
sign_app "$app"

# Two copies: build/<Product>.app for the person using it, and
# build/<Product>-test.app for the test scripts, so tests never touch a copy
# that is in use. The test copy gets its own bundle id (<id>.test): with the
# same id, macOS treats both as one app, so a crash in a test counted toward
# the owner's app ("reopen windows?" at its next start) and Finder or the
# Dock could open the test copy instead. Tests still pass their own
# --user-data-dir; the bundle id does not choose the profile folder.
for dest in "$ROOT/build/$product-test.app" "$ROOT/build/$product.app"; do
  if pgrep -f "$dest/Contents/" >/dev/null; then
    die "$dest is running; quit it and re-run this script (the new build is at $app)"
  fi
  rm -rf "$dest"
  cp -R "$app" "$dest"
done
test_app="$ROOT/build/$product-test.app"
main_id=$(/usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$test_app/Contents/Info.plist")
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier $main_id.test" "$test_app/Contents/Info.plist" \
  || die "could not set the test copy's bundle id"
sign_app "$test_app"
say "done"
printf '%s\n' "$dest"
