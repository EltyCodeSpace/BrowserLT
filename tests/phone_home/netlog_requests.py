# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""List the outbound requests recorded in a Chromium --log-net-log file.

Usage: python3 netlog_requests.py <file>
Prints one URL per line. Exit 0 if there are none, 1 if there are, 2 on error.
"""

import json
import sys
from urllib.parse import urlsplit

# Schemes that never leave the browser.
INTERNAL_SCHEMES = {"chrome", "chrome-extension", "data", "blob", "devtools", "about"}
# How many closing braces to try when repairing a truncated log.
MAX_REPAIR_ATTEMPTS = 200


class NetLogError(Exception):
    pass


def _parse(log_text):
    try:
        return json.loads(log_text)
    except ValueError:
        pass
    # Chromium leaves the log unfinished if the browser is killed. Cut back to
    # the last complete event and close the array and object again.
    end = len(log_text)
    for _ in range(MAX_REPAIR_ATTEMPTS):
        end = log_text.rfind("}", 0, end)
        if end < 0:
            break
        try:
            return json.loads(log_text[: end + 1] + "]}")
        except ValueError:
            pass
    raise NetLogError("network log is not valid JSON and could not be repaired")


def outbound_requests(log_text):
    data = _parse(log_text)
    try:
        start_job = data["constants"]["logEventTypes"]["URL_REQUEST_START_JOB"]
        events = data["events"]
    except (KeyError, TypeError):
        raise NetLogError("network log has no URL_REQUEST_START_JOB event type or no events")
    if not events:
        raise NetLogError("network log contains no events")

    urls = []
    for event in events:
        if not isinstance(event, dict) or event.get("type") != start_job:
            continue
        params = event.get("params")
        url = params.get("url") if isinstance(params, dict) else None
        if not url or urlsplit(url).scheme.lower() in INTERNAL_SCHEMES or url in urls:
            continue
        urls.append(url)
    return urls


def main(argv):
    if len(argv) != 2:
        print("usage: netlog_requests.py <file>", file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            urls = outbound_requests(f.read())
    except (OSError, UnicodeDecodeError, NetLogError) as e:
        print(f"netlog_requests: {e}", file=sys.stderr)
        return 2
    for url in urls:
        print(url)
    return 1 if urls else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
