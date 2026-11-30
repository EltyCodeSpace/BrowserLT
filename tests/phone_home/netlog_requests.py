# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""List the outbound requests recorded in a Chromium --log-net-log file.

Usage: python3 netlog_requests.py [--strict] <file>
Prints one line per URL request and per DNS lookup or socket connection.
Exit 0 if there are none, 1 if there are, 2 on error. With --strict a log that
had to be repaired (the browser did not finish writing it) is an error too.
"""

import json
import sys
from urllib.parse import urlsplit

# Schemes that never leave the browser.
INTERNAL_SCHEMES = {"chrome", "chrome-extension", "data", "blob", "devtools", "about"}
# Network activity that is not a URL request: DNS lookups, preconnects and
# other sockets. Any of these means the browser touched the network.
NETWORK_EVENT_TYPES = (
    "HOST_RESOLVER_MANAGER_REQUEST", "HOST_RESOLVER_DNS_TASK",
    "HOST_RESOLVER_SYSTEM_TASK", "DNS_TRANSACTION", "TCP_CONNECT",
    "TCP_CONNECT_ATTEMPT", "UDP_CONNECT", "SSL_CONNECT", "QUIC_SESSION",
    "SOCKET_ALIVE",
)
# How many closing braces to try when repairing a truncated log.
MAX_REPAIR_ATTEMPTS = 200


class NetLogError(Exception):
    pass


def _parse(log_text):
    """Returns (data, repaired)."""
    try:
        return json.loads(log_text), False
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
            return json.loads(log_text[: end + 1] + "]}"), True
        except ValueError:
            pass
    raise NetLogError("network log is not valid JSON and could not be repaired")


def _describe(params):
    if not isinstance(params, dict):
        return ""
    for key in ("host", "address", "url", "server_address"):
        if params.get(key):
            return str(params[key])
    return ""


def outbound_requests(log_text, strict=False):
    data, repaired = _parse(log_text)
    if strict and repaired:
        raise NetLogError("network log is incomplete (the browser did not finish writing it)")
    try:
        types = data["constants"]["logEventTypes"]
        start_job = types["URL_REQUEST_START_JOB"]
        events = data["events"]
    except (KeyError, TypeError):
        raise NetLogError("network log has no URL_REQUEST_START_JOB event type or no events")
    if not events:
        raise NetLogError("network log contains no events")

    network = {types[name]: name for name in NETWORK_EVENT_TYPES if name in types}
    urls = []
    for event in events:
        if not isinstance(event, dict):
            continue
        if event.get("type") in network:
            line = f"{network[event['type']]} {_describe(event.get('params'))}".rstrip()
            if line not in urls:
                urls.append(line)
            continue
        if event.get("type") != start_job:
            continue
        params = event.get("params")
        url = params.get("url") if isinstance(params, dict) else None
        if not url or urlsplit(url).scheme.lower() in INTERNAL_SCHEMES or url in urls:
            continue
        urls.append(url)
    return urls


def main(argv):
    strict = "--strict" in argv[1:]
    args = [a for a in argv[1:] if a != "--strict"]
    if len(args) != 1:
        print("usage: netlog_requests.py [--strict] <file>", file=sys.stderr)
        return 2
    try:
        with open(args[0], encoding="utf-8") as f:
            urls = outbound_requests(f.read(), strict=strict)
    except (OSError, UnicodeDecodeError, NetLogError) as e:
        print(f"netlog_requests: {e}", file=sys.stderr)
        return 2
    for url in urls:
        print(url)
    return 1 if urls else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
