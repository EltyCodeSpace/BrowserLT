# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks that a lookalike host gets no DNS lookup, no request and no socket
before the user chooses (plan 2026-12-01-lookalike-warning, Task 7).

Usage: no_network_macos.py [--preload] [--control] [<app bundle> [<chromedriver>]]
Defaults: $LT_APP, else build/LT Browser-test.app; $LT_CHROMEDRIVER, else
third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver.

Main run: starts the browser through chromedriver with a fresh profile (the
default mode, "lookalike letters"), --lt-test-actions and --log-net-log, and
with chromedriver's default --disable-background-networking left out
(excludeSwitches), so the browser does what a person's browser would do. Like
tests/command_bar/no_network_macos.py it drives the command bar through the
debug page chrome://lt-command-bar-internals/: it opens the bar (?open=new),
types http://xn--pple-43d.com/ (аpple.com, ?type=) and presses Enter
(?key=enter). The bar may preconnect to what is typed, which is why the check
is done here and not only on the navigation. After 5 s the browser is asked to
quit (so its network log is complete) and the log is read.

The browser does NOT get --host-resolver-rules: the name has to reach the real
resolver for the check to mean anything, and so the control run does look
the name up for real (one DNS lookup, and a connection if the name resolves).

Two independent records are kept, as in the command bar test: the browser's
own network log, and every Internet socket the profile's processes hold,
sampled with `lsof -i` every 2 s from outside (the loopback sockets of
chromedriver's DevTools connection are left out). Every event of the whole
network log whose parameters name the host (any event type: URL requests,
HOST_RESOLVER_*, connect jobs, sockets) counts as traffic for the host, except
those of the cookie store (a read of its own database file, which is disk). The
sockets cannot be told apart by host and are printed for information; a
socket without a DNS lookup or connect job for the host in the log would
have no way to be made to it.

A main run that sees no warning page in any tab has not shown anything (Enter
might not have reached the bar) and exits 2 instead of passing.

--preload: the same run with "Preload pages" on (Settings > Performance; the
preference net.network_prediction_options set to 0, "standard", through the
prefs capability; LT's default is 2, off). With it the browser preconnects and
looks up hosts it expects to be loaded: at the start of a navigation, for
what is typed in the address bar, for links. The run reads the preference
back from chrome://prefs-internals and exits 2 when it is not 0. It must
pass like the main run: no DNS lookup, connection or request for the host.
Without the guard in the preconnect layer (patch 0016) it fails with a
preconnect and DNS lookups for the host (final review I1, 2026-12-02).

--control: the same run, but with the mode preference
browserlt.lookalike_warning.mode set to 0 ("Nooit") through chromedriver's
prefs capability (written to the profile before start). The browser then loads
the host, and the run must FAIL (exit 1) with a DNS lookup or URL request for
xn--pple-43d.com in the log and no warning page; that shows the main run's
check is not empty.

Exit 0 pass, 1 fail, 2 the test could not run (the app is already running,
the browser or chromedriver did not start, the bar did not open, the network
log is incomplete, socket sampling failed, no warning page in the main run, or
--control saw no traffic for the host, --preload and the preference is not 0).
--preload --control is the control with "Preload pages" on.
"""

import json
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "command_bar"))
sys.path.insert(0, str(ROOT / "tests" / "spaces"))
sys.path.insert(0, str(ROOT / "tests" / "phone_home"))
sys.path.insert(0, str(ROOT / "tests"))
from lt_test_env import extra_browser_args  # noqa: E402
from no_network_macos import (INTERNALS, NotRun, SocketSampler,  # noqa: E402
                              devtools_port, is_devtools, netlog_events, page,
                              summary)
from netlog_requests import NetLogError, _parse  # noqa: E402
from spaces_macos import (Session, browser_pid, call, free_port,  # noqa: E402
                          wait_for_exit)

HOST = "xn--pple-43d.com"           # аpple.com
ADDRESS = f"http://{HOST}/"
MODE_PREF = {"browserlt": {"lookalike_warning": {"mode": 0}}}
PRELOAD_PREF = {"net": {"network_prediction_options": 0}}   # "Preload pages", standard
PREFS = "chrome://prefs-internals/"
AFTER_ENTER = 5                     # seconds the browser is left alone after Enter
SETTLE = 5                          # seconds after start before the window starts


def start(base, binary, profile, extra, prefs=None):
    """A Session like spaces_macos.Session, but with chromedriver's
    --disable-background-networking default left out."""
    options = {
        "binary": str(binary),
        "args": [f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run", *extra,
                 *extra_browser_args()],
        "excludeSwitches": ["disable-background-networking"]}
    if prefs:
        options["prefs"] = prefs
    caps = {"capabilities": {"alwaysMatch": {"goog:chromeOptions": options}}}
    s = Session.__new__(Session)
    s.base = base
    s.sid = call("POST", f"{base}/session", caps)["sessionId"]
    s.url = f"{base}/session/{s.sid}"
    return s


def host_events(path):
    """Every event of the network log (any type) whose parameters name the
    host, as (unix ms, event type, source type, source id, parameters)."""
    with open(path, encoding="utf-8") as f:
        data, repaired = _parse(f.read())
    if repaired:
        raise NetLogError("network log is incomplete (the browser did not finish writing it)")
    try:
        constants = data["constants"]
        types = {v: k for k, v in constants["logEventTypes"].items()}
        sources = {v: k for k, v in constants["logSourceType"].items()}
        offset = int(constants["timeTickOffset"])
        events = data["events"]
    except (KeyError, TypeError, ValueError):
        raise NetLogError("network log has no event types, source types, time offset or events")
    found = []
    for e in events:
        if not isinstance(e, dict) or "pple-43d" not in json.dumps(e.get("params"), ensure_ascii=False).lower():
            continue
        src = e.get("source") or {}
        found.append((int(e.get("time", 0)) + offset, types.get(e.get("type"), e.get("type")),
                      sources.get(src.get("type"), src.get("type")), src.get("id"),
                      json.dumps(e.get("params"), ensure_ascii=False)))
    return found


def look_at_tabs(s):
    """For every tab: its address and whether it shows the lookalike warning
    (the page's body has the class lookalike-url)."""
    tabs = []
    for handle in s.handles():
        s.use(handle)
        url = call("GET", f"{s.url}/url")
        try:
            warn = call("POST", f"{s.url}/execute/sync", {
                "script": "return !!(document.body && "
                          "document.body.classList.contains('lookalike-url'));",
                "args": []})
        except RuntimeError:
            warn = None
        tabs.append((url, warn))
    return tabs


def prediction_option(s):
    """net.network_prediction_options as the running browser has it, read
    from chrome://prefs-internals in the current tab (None when absent)."""
    call("POST", f"{s.url}/url", {"url": PREFS})
    text = call("POST", f"{s.url}/execute/sync",
                {"script": "return document.body.innerText;", "args": []})
    try:
        node = json.loads(text).get("net", {}).get("network_prediction_options")
    except (ValueError, AttributeError):
        return None
    return node.get("value") if isinstance(node, dict) else None


def network_run(base, binary, work, control, preload):
    profile = work / "profile"
    netlog = work / "netlog.json"
    prefs = {}
    if control:
        prefs.update(MODE_PREF)
    if preload:
        prefs.update(PRELOAD_PREF)
    s = start(base, binary, profile, ("--lt-test-actions", f"--log-net-log={netlog}"),
              prefs or None)
    sampler = SocketSampler(profile)
    sampler.thread.start()
    run_start = time.time()
    tabs = []
    try:
        pid = browser_pid(profile)
        if pid is None:
            raise NotRun("the browser process was not found")
        command = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)],
                                 capture_output=True, text=True).stdout
        if "disable-background-networking" in command:
            raise NotRun("the browser was started with --disable-background-networking")
        if "host-resolver-rules" in command:
            raise NotRun("the browser was started with --host-resolver-rules")
        s.use(s.handles()[0])
        option = prediction_option(s)
        print(f"net.network_prediction_options: {option}")
        if preload and option != 0:
            raise NotRun(f"--preload: net.network_prediction_options is {option}, not 0")
        st = page(s)
        if not st or st.get("test_actions") is not True:
            raise NotRun(f"the debug page does not run test actions: {st}")
        time.sleep(SETTLE)      # let start-up settle

        window_start = time.time()
        st = page(s, "?open=new")
        if not st or st.get("open") is not True:
            raise NotRun(f"?open=new did not open the bar: {st}")
        st = page(s, "?type=" + urllib.parse.quote(ADDRESS, safe=""))
        if not st or st.get("text") != ADDRESS:
            raise NotRun(f"typing {ADDRESS!r} did not reach the bar: {st}")
        print(f"typed {ADDRESS!r}: {len(st.get('rows', []))} rows")
        time.sleep(2)
        # Enter, then no more page(): it would load the debug page in this
        # tab again, which could cancel a navigation that ran in this tab.
        call("POST", f"{s.url}/url", {"url": INTERNALS + "?key=enter"})
        answer = call("POST", f"{s.url}/execute/sync",
                      {"script": "return document.body.innerText;", "args": []})
        print(f"Enter: {answer.strip()[:200]}")
        time.sleep(AFTER_ENTER)
        tabs = look_at_tabs(s)
        window_end = time.time()
        if subprocess.run(["kill", "-0", str(pid)]).returncode != 0:
            raise NotRun("the browser exited during the test")
        dport = devtools_port(profile)
    finally:
        sampler.stop.set()
        sampler.thread.join(timeout=30)
        try:
            s.quit()
        except RuntimeError:
            pass
        if not wait_for_exit(profile):
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
            raise NotRun("the browser did not quit")
    run_end = time.time()

    if sampler.error is not None:
        raise NotRun(f"socket sampling failed: {type(sampler.error).__name__}: {sampler.error}")
    if sampler.samples == 0:
        raise NotRun("no socket samples were taken")
    in_window = sum(1 for t in sampler.times if window_start <= t <= window_end)
    needed = int((window_end - window_start) / 2) - 1
    if in_window < needed:
        raise NotRun(f"only {in_window} socket samples in the window, at least {needed} needed")
    events, log_size = netlog_events(netlog)
    mine = host_events(netlog)
    print(f"network log: {log_size} events; DevTools port {dport}; {sampler.samples} socket samples "
          f"({in_window} in the window, at least {needed} needed); "
          f"window {window_end - window_start:.0f} s of {run_end - run_start:.0f} s")
    print("tabs after Enter:")
    for url, warn in tabs:
        print(f"     {url}  warning page: {warn}")
    devtools = sorted({l for _, l in sampler.lines if is_devtools(l, dport)})
    if devtools:
        print(f"left out (chromedriver's DevTools connection on port {dport}):")
        for line in devtools:
            print(f"     {line}")
    sockets = [(t, l) for t, l in sampler.lines if not is_devtools(l, dport)]
    lo, hi = window_start * 1000, window_end * 1000
    summary(events, [l for _, l in sockets], "whole run")
    summary([e for e in events if lo <= e[0] <= hi],
            [l for t, l in sockets if window_start <= t <= window_end],
            "window (open the bar to the end)")

    print(f"events naming {HOST} (any type, whole log): {len(mine)}")
    for when, etype, stype, sid, params in mine:
        print(f"     {when - window_start * 1000:+8.0f} ms  {stype}#{sid}  {etype}  {params[:160]}")
    # The cookie store reads its own database file for the host's domain once
    # the address is in the browser; that is disk, not network, and no other
    # source type is left out.
    mine = [m for m in mine if m[2] != "COOKIE_STORE"]
    print(f"of those, not from the local cookie store: {len(mine)}")
    dns = [m for m in mine if m[1].startswith(("HOST_RESOLVER", "DNS_"))]
    requests = [m for m in mine if m[1] == "URL_REQUEST_START_JOB"]
    connects = [m for m in mine if m[1].startswith(("TCP_CONNECT", "SSL_CONNECT", "QUIC", "SOCKET_"))
                or "CONNECT_JOB" in m[1]]
    print(f"for {HOST}: {len(dns)} DNS events, {len(requests)} URL requests, "
          f"{len(connects)} connect/socket events")
    warned = any(w for _, w in tabs)

    if control:
        if warned:
            print("ERROR: the control run showed a warning page; mode 0 did not take effect")
            return 2
        if dns or requests:
            print(f"FAIL: with mode 0 the browser looked up or requested {HOST} "
                  "(expected for --control)")
            return 1
        print(f"ERROR: control saw no DNS lookup or request for {HOST} — test is broken")
        return 2
    if not warned:
        print("ERROR: no tab shows the warning page, so nothing was shown — the test did not "
              "reach the check")
        return 2
    if mine:
        print(f"FAIL: the log names {HOST} before the user chose")
        return 1
    print(f"PASS: the warning page was shown and the network log never names {HOST} "
          f"(no DNS lookup, request or connection)")
    return 0


def main(argv):
    flags = [a for a in argv[1:] if a.startswith("--")]
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) > 2 or len(flags) != len(set(flags)) or not set(flags) <= {"--control", "--preload"}:
        print(__doc__, file=sys.stderr)
        return 2
    import os
    app = pathlib.Path(args[0] if args else
                       os.environ.get("LT_APP", ROOT / "build" / "LT Browser-test.app")).resolve()
    driver = pathlib.Path(args[1] if len(args) > 1 else os.environ.get(
        "LT_CHROMEDRIVER",
        ROOT / "third_party/ungoogled-chromium-macos/build/src/out/Default/chromedriver")).resolve()
    try:
        with open(app / "Contents" / "Info.plist", "rb") as f:
            binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    except OSError as e:
        print(f"lookalike no network: no app at {app}: {e}", file=sys.stderr)
        return 2
    if not driver.exists():
        print(f"lookalike no network: no chromedriver at {driver}", file=sys.stderr)
        return 2
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"lookalike no network: {app} is already running; quit it first", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(line_buffering=True)
    print(f"app: {app}")

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-lookalike-net-"))
    driver_proc = None
    try:
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"
        return network_run(base, binary, work, "--control" in flags, "--preload" in flags)
    except (NotRun, NetLogError, RuntimeError, OSError) as e:
        print(f"lookalike no network: the test could not run: {e}", file=sys.stderr)
        return 2
    finally:
        if driver_proc is not None:
            driver_proc.terminate()
            try:
                driver_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                driver_proc.kill()
        subprocess.run(["pkill", "-9", "-f", f"user-data-dir={work}/profile"], check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
