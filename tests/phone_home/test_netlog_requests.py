# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import json, unittest
from netlog_requests import outbound_requests, NetLogError

def log(events, types=None):
    types = types or {"URL_REQUEST_START_JOB": 2, "SOCKET_ALIVE": 7}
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

    def test_empty_log_is_an_error(self):
        with self.assertRaises(NetLogError):
            outbound_requests(log([]))

    def test_missing_event_type_is_an_error(self):
        with self.assertRaises(NetLogError):
            outbound_requests(log([{"type": 7, "params": {}}], types={"SOCKET_ALIVE": 7}))

if __name__ == "__main__":
    unittest.main()
