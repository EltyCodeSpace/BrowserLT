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
# Usage: run-macos.sh <app bundle> [seconds] [extra browser args...]
#   seconds defaults to 600. Extra args are for the positive control, e.g.
#   run-macos.sh build/BrowserLT.app 25 https://example.com   (must FAIL)
#
# Exit: 0 no requests and no sockets, 1 something was seen, 2 the test itself
# could not run (bad log, browser did not start).
#
# Not covered: opening and closing the settings page (the design's test step);
# driving the UI needs a macOS permission that blocks when nobody is present.

set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
app="${1:?usage: run-macos.sh <app bundle> [seconds] [extra browser args...]}"
seconds="${2:-600}"
shift; [[ $# -gt 0 ]] && shift
app="$(cd "$app" && pwd)"
[[ "$seconds" =~ ^[0-9]+$ ]] || { echo "run-macos: seconds must be a whole number" >&2; exit 2; }
command -v lsof >/dev/null || { echo "run-macos: lsof not found" >&2; exit 2; }
exe="$app/Contents/MacOS/$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$app/Contents/Info.plist")"

if pgrep -f "$app/Contents/" >/dev/null; then
  echo "run-macos: $app is already running; quit it first" >&2
  exit 2
fi

work="$(mktemp -d)"
cleanup() {
  pkill -TERM -f "$app/Contents/" 2>/dev/null || true
  for _ in $(seq 1 25); do pgrep -f "$app/Contents/" >/dev/null || break; sleep 1; done
  pkill -9 -f "$app/Contents/" 2>/dev/null || true
  rm -rf "$work"
}
trap cleanup EXIT

# --use-mock-keychain: a fresh profile otherwise blocks on a keychain prompt.
# --net-log-duration: the browser only writes its log to disk lazily and does
# not flush it when killed; this makes it close and flush the log itself after
# the test period, so the log is complete.
"$exe" --use-mock-keychain --user-data-dir="$work/profile" --no-first-run \
  --log-net-log="$work/netlog.json" --net-log-duration="$seconds" "$@" >/dev/null 2>&1 &
browser_pid=$!

sleep 3
pgrep -f "$app/Contents/" >/dev/null || { echo "run-macos: the browser did not start" >&2; exit 2; }

end=$((SECONDS + seconds + 8))   # a few seconds past the log's own end
: > "$work/sockets.txt"
samples=0
while (( SECONDS < end )); do
  # A browser that dies mid-run leaves a log that looks clean; that is an error.
  kill -0 "$browser_pid" 2>/dev/null || { echo "run-macos: the browser exited during the test" >&2; exit 2; }
  samples=$((samples + 1))
  for pid in $(pgrep -f "$app/Contents/" || true); do
    # lsof exits 1 when a process has no sockets, which is the normal case.
    { lsof -nP -a -p "$pid" -i 2>/dev/null || true; } | awk 'NR>1 {print $1, $8, $9, $10}'
  done >> "$work/sockets.txt"
  sleep 2
done

pkill -TERM -f "$app/Contents/" 2>/dev/null || true
for _ in $(seq 1 25); do pgrep -f "$app/Contents/" >/dev/null || break; sleep 1; done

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
  echo "PASS: no requests in the network log and no sockets in ${seconds}s"
  exit 0
fi
echo "FAIL: the browser used the network (see above)"
exit 1
