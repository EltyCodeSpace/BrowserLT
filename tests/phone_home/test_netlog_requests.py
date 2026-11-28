# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import json, unittest
from netlog_requests import outbound_requests, NetLogError

def log(events, types=None):
    types = types or {"URL_REQUEST_START_JOB": 2, "COOKIE_STORE_ALIVE": 7, "HOST_RESOLVER_MANAGER_REQUEST": 9, "TCP_CONNECT": 10}
    return json.dumps({"constants": {"logEventTypes": types}, "events": events})

class NetlogTests(unittest.TestCase):
    def test_lists_urls_of_started_requests(self):
        text = log([{"type": 2, "params": {"url": "https://a.example/x"}},
                    {"type": 7, "params": {}}])
        self.assertEqual(outbound_requests(text), ["https://a.example/x"])

    def test_ignores_internal_schemes(self):
        text = log([{"type": 2, "params": {"url": u}} for u in
                    ["chrome://settings/", "chrome-extension://abc/x.js",
                     "data:text/plain,hi", "blob:https://a.example/1",
                     "devtools://devtools/x", "about:blank"]]
                   + [{"type": 7, "params": {}}])
        self.assertEqual(outbound_requests(text), [])

    def test_deduplicates_keeping_first_seen_order(self):
        text = log([{"type": 2, "params": {"url": "https://b.example/"}},
                    {"type": 2, "params": {"url": "https://a.example/"}},
                    {"type": 2, "params": {"url": "https://b.example/"}}])
        self.assertEqual(outbound_requests(text),
                         ["https://b.example/", "https://a.example/"])

    def test_truncated_log_is_parsed(self):
        text = log([{"type": 2, "params": {"url": "https://a.example/"}},
                    {"type": 7, "params": {}}])
        cut = text[: text.rindex("{")]          # drop the last event and the closing ]}
        self.assertEqual(outbound_requests(cut), ["https://a.example/"])

    def test_dns_and_sockets_count_as_network_use(self):
        text = log([{"type": 9, "params": {"host": "update.example"}},
                    {"type": 10, "params": {"address": "203.0.113.5:443"}},
                    {"type": 7, "params": {}}])
        self.assertEqual(outbound_requests(text),
                         ["HOST_RESOLVER_MANAGER_REQUEST update.example",
                          "TCP_CONNECT 203.0.113.5:443"])

    def test_truncated_log_is_an_error_when_strict(self):
        text = log([{"type": 7, "params": {}}, {"type": 7, "params": {}}])
        cut = text[: text.rindex("{")]
        with self.assertRaises(NetLogError):
            outbound_requests(cut, strict=True)

    def test_empty_log_is_an_error(self):
        with self.assertRaises(NetLogError):
            outbound_requests(log([]))

    def test_missing_event_type_is_an_error(self):
        with self.assertRaises(NetLogError):
            outbound_requests(log([{"type": 7, "params": {}}], types={"COOKIE_STORE_ALIVE": 7}))

if __name__ == "__main__":
    unittest.main()
