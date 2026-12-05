# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Switches for the browser tests. The browser runs headless (without windows)
so that a test run never interrupts the person at the keyboard; set
LT_TEST_WINDOW=1 for a run with visible windows."""

import os


def headless():
    return os.environ.get("LT_TEST_WINDOW") != "1"


def extra_browser_args():
    """Browser arguments every test appends to the ones it builds itself."""
    return ["--headless=new"] if headless() else []


def start_page_args():
    """The about:blank start page. Not in headless mode, which takes one start
    URL only, and the value after -AppleLanguages counts as one (the tests make
    the blank tab themselves there)."""
    return ["about:blank"] if not headless() else []
