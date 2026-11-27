# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

import unittest
from measure import read_sites, sum_rss_kb, format_result, measurement_is_valid

PS = """  PID    RSS COMM
  101 204800 /Apps/BrowserLT.app/Contents/MacOS/BrowserLT
  102 102400 /Apps/BrowserLT.app/Contents/Frameworks/BrowserLT Framework.framework/Helpers/BrowserLT Helper (Renderer).app/Contents/MacOS/BrowserLT Helper (Renderer)
  201 512000 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
  301   1024 /usr/sbin/cfprefsd
"""

class MeasureTests(unittest.TestCase):
    def test_only_counts_processes_inside_bundle(self):
        self.assertEqual(sum_rss_kb(PS, "/Apps/BrowserLT.app"), (307200, 2))

    def test_bundle_path_must_match_whole_component(self):
        self.assertEqual(sum_rss_kb(PS, "/Apps/Browser"), (0, 0))

    def test_sites_file_parsing(self):
        urls = [f"https://s{i}.example/" for i in range(20)]
        text = "# comment\n\n" + "\n".join(urls) + "\n   \n"
        self.assertEqual(read_sites(text), urls)

    def test_wrong_number_of_sites_is_an_error(self):
        with self.assertRaises(ValueError):
            read_sites("https://only.example/\n")

    def test_format_result_rounds_kb_to_whole_mb(self):
        self.assertEqual(format_result(307200, 2), "total_mb=300 processes=2")
        self.assertEqual(format_result(1024 * 10 + 600, 3), "total_mb=11 processes=3")

    def test_measurement_invalid_when_process_exited_early(self):
        self.assertFalse(measurement_is_valid(exited=True, process_count=5))

    def test_measurement_invalid_when_no_processes_counted(self):
        self.assertFalse(measurement_is_valid(exited=False, process_count=0))

    def test_measurement_valid_when_running_with_processes(self):
        self.assertTrue(measurement_is_valid(exited=False, process_count=1))

if __name__ == "__main__":
    unittest.main()
