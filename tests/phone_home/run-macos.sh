#!/usr/bin/env bash
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Phone-home test for macOS: starts the browser idle with a fresh profile,
# records every network request it starts (the browser's own network log) and,
# independently, every network socket its processes hold (lsof, sampled from
# outside). Passes only if both are empty.
#
# Usage: run-macos.sh <app bundle> [seconds] [--settings] [extra browser args...]
#   seconds defaults to 600. Extra args are for the positive control, e.g.
#   run-macos.sh build/BrowserLT.app 25 https://example.com   (must FAIL)
#
#   --settings: halfway through, open the settings page by starting the
#   executable a second time with the same profile and
#   chrome://settings/resetProfileSettings (it hands the URL to the running
#   browser and exits; `open -a` is not used). That is the only settings URL
#   Chromium accepts from the command line on macOS; chrome://settings/ and
#   chrome://settings/privacy are silently dropped
#   (chrome/browser/ui/startup/url_util.cc, ValidateLaunchUrlWebUnsafe). It
#   loads the whole settings page with the reset dialog showing; nothing is
#   reset. The browser's session file must not hold the URL before the second
#   start and must hold it after, or the test did not run.
#
# Exit: 0 no requests and no sockets, 1 something was seen, 2 the test itself
# could not run (bad log, browser did not start, settings step not confirmed).
#
# Not covered: other settings sub-pages (privacy and so on) and closing the
# settings page (the design's test step); both need UI automation, which needs
# a macOS permission that blocks when nobody is present. The settings tab
# stays open until the browser quits at the end.

set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
app="${1:?usage: run-macos.sh <app bundle> [seconds] [--settings] [extra browser args...]}"
seconds="${2:-600}"
shift; [[ $# -gt 0 ]] && shift
settings=0
if [[ "${1:-}" == "--settings" ]]; then settings=1; shift; fi
app="$(cd "$app" && pwd)"
[[ "$seconds" =~ ^[0-9]+$ ]] || { echo "run-macos: seconds must be a whole number" >&2; exit 2; }
command -v lsof >/dev/null || { echo "run-macos: lsof not found" >&2; exit 2; }
exe="$app/Contents/MacOS/$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$app/Contents/Info.plist")"

if pgrep -f "$app/Contents/" >/dev/null; then
  echo "run-macos: $app is already running; quit it first" >&2
  exit 2
fi

work="$(mktemp -d)"
profile="$work/profile"
# Every process of this run carries its own profile path; stopping by that
# pattern never touches another copy of the app.
mine="user-data-dir=$profile"
stop_browser() {
  pkill -TERM -f "$mine" 2>/dev/null || true
  for _ in $(seq 1 25); do pgrep -f "$mine" >/dev/null || break; sleep 1; done
}
cleanup() {
  stop_browser
  pkill -9 -f "$mine" 2>/dev/null || true
  rm -rf "$work"
}
trap cleanup EXIT

settings_url="chrome://settings/resetProfileSettings"
# chrome:// URLs recorded in the browser's session files (tabs and their
# navigations), one per line.
session_urls() {
  { grep -a -o -h 'chrome://[A-Za-z0-9/.-]*' "$profile/Default/Sessions/"* 2>/dev/null || true; } | sort -u
}
# Browser processes of this run that are not helpers (no --type= switch).
main_processes() {
  local n=0 pid
  for pid in $(pgrep -f "$mine" || true); do
    ps -o command= -p "$pid" 2>/dev/null | grep -q -- '--type=' || n=$((n + 1))
  done
  echo "$n"
}

# Headless unless LT_TEST_WINDOW=1, so a run does not interrupt anyone (see
# tests/lt_test_env.py).
headless=()
if [[ "${LT_TEST_WINDOW:-}" != "1" ]]; then headless=(--headless=new); fi

# --use-mock-keychain: a fresh profile otherwise blocks on a keychain prompt.
# --net-log-duration: the browser only writes its log to disk lazily and does
# not flush it when killed; this makes it close and flush the log itself after
# the test period, so the log is complete.
"$exe" --use-mock-keychain --user-data-dir="$profile" --no-first-run \
  --log-net-log="$work/netlog.json" --net-log-duration="$seconds" \
  ${headless[@]+"${headless[@]}"} "$@" >/dev/null 2>&1 &
browser_pid=$!

sleep 3
pgrep -f "$mine" >/dev/null || { echo "run-macos: the browser did not start" >&2; exit 2; }

end=$((SECONDS + seconds + 8))   # a few seconds past the log's own end
half=$((SECONDS + seconds / 2))
: > "$work/sockets.txt"
samples=0
second_pid=""
second_done=0
settings_seen=""
settings_ok=1
while (( SECONDS < end )); do
  # A browser that dies mid-run leaves a log that looks clean; that is an error.
  kill -0 "$browser_pid" 2>/dev/null || { echo "run-macos: the browser exited during the test" >&2; exit 2; }

  if (( settings )) && [[ -z "$second_pid" ]] && (( SECONDS >= half )); then
    before="$(session_urls)"
    echo "settings: at ${SECONDS}s the session holds: $(echo $before)"
    if [[ -z "$before" ]] || grep -qxF "$settings_url" <<<"$before"; then
      echo "run-macos: the session should exist and not yet hold $settings_url" >&2
      settings_ok=0
    fi
    # No net-log switches: the running browser owns the log.
    "$exe" --use-mock-keychain --user-data-dir="$profile" --no-first-run \
      ${headless[@]+"${headless[@]}"} "$settings_url" >"$work/second-launch.txt" 2>&1 &
    second_pid=$!
    second_start=$SECONDS
  fi
  if [[ -n "$second_pid" ]] && (( ! second_done )); then
    if ! kill -0 "$second_pid" 2>/dev/null; then
      second_rc=0
      wait "$second_pid" || second_rc=$?
      second_done=1
      echo "settings: second launch exited after $((SECONDS - second_start))s (exit $second_rc);" \
        "browser main processes for this profile: $(main_processes)"
    elif (( SECONDS - second_start > 20 )); then
      echo "run-macos: the second launch did not hand the URL over and exit within 20s" >&2
      exit 2
    fi
  fi
  if [[ -n "$second_pid" && -z "$settings_seen" ]] && session_urls | grep -qxF "$settings_url"; then
    settings_seen=$((SECONDS - second_start))
    echo "settings: $settings_url in the session ${settings_seen}s after the second launch"
  fi

  samples=$((samples + 1))
  for pid in $(pgrep -f "$app/Contents/" || true); do
    # lsof exits 1 when a process has no sockets, which is the normal case.
    { lsof -nP -a -p "$pid" -i 2>/dev/null || true; } | awk 'NR>1 {print $1, $8, $9, $10}'
  done >> "$work/sockets.txt"
  sleep 2
done

if (( settings )); then
  if [[ -z "$second_pid" || -z "$settings_seen" ]] || (( ! second_done )); then
    echo "run-macos: the settings step was not confirmed (second launch or session entry missing)" >&2
    settings_ok=0
  fi
  echo "settings: session at the end: $(echo $(session_urls))"
fi

stop_browser

set +e
python3 "$here/netlog_requests.py" --strict "$work/netlog.json"
log_rc=$?
set -e
(( samples > 0 )) || { echo "run-macos: no socket samples were taken" >&2; exit 2; }
sockets="$(sort -u "$work/sockets.txt")"
if [[ -n "$sockets" ]]; then
  echo "sockets held by the browser:"
  echo "$sockets"
fi

(( log_rc == 2 )) && exit 2
if (( log_rc == 0 )) && [[ -z "$sockets" ]]; then
  (( settings_ok )) || exit 2
  echo "PASS: no requests in the network log and no sockets in ${seconds}s$( (( settings )) && echo ", $settings_url opened halfway")"
  exit 0
fi
echo "FAIL: the browser used the network (see above)"
exit 1
