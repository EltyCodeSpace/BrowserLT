# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Checks that typing in the command bar uses no network, and that using the
bar does not grow the browser's memory (plan 1c Task 8).

Usage: no_network_macos.py <app bundle> <chromedriver> [--control | --memory]

Default (the network check): starts the browser through chromedriver with a
fresh profile, --lt-test-actions and --log-net-log, and with chromedriver's
default --disable-background-networking left out (excludeSwitches), so the
browser does what a person's browser would do. Through the debug page
chrome://lt-command-bar-internals/ it opens the bar (?open=new) and types, one
after the other and without Enter, g, gi, git, github, example.com,
https://example.org/x, "lt command bar privacy" and "weather tomorrow"
(?type=), 2 s after each, then presses Esc (?key=esc). The debug page is read
without activating its window, as in command_bar_macos.py.

Two independent records are kept, as in tests/phone_home/run-macos.sh:
 - the browser's own network log, read with tests/phone_home/netlog_requests.py
   rules: URL requests (not chrome://, devtools:// and the other internal
   schemes), DNS lookups, and connections (TCP, UDP, TLS, QUIC, sockets);
 - every Internet socket the profile's processes hold, sampled with
   `lsof -i` every 2 s from outside.
chromedriver itself talks to the browser over DevTools on 127.0.0.1; sockets
on the loopback address with the browser's DevTools port (read from the
profile's DevToolsActivePort file) are that connection and are left out.
Nothing else is left out.

The window counted is from just before ?open=new to 5 s after Esc. Totals for
the whole run (start to quit) are printed too. Passes when the window has 0
requests, 0 DNS lookups, 0 connections and 0 sockets.

--control: the same run, but Enter is pressed on example.com before Esc. The
browser then loads example.com, and the run must FAIL (exit 1) with
example.com among the requests or DNS lookups; that shows the test sees
traffic.

--memory: opens the bar and closes it (Esc) once, waits 3 s and reads the
resident size (ps -o rss) of the browser process (the process with this run's
profile and no --type=). Then 20 times: open, type git, wait 1 s, Esc. Waits
3 s and reads it again. Passes when the second value is at most 5,120 KB above
the first.

Exit 0 pass, 1 fail, 2 the test could not run (app already running, the
browser did not start or exited during the run, the network log is
incomplete, socket sampling failed or took too few samples in the window,
--control saw no example.com traffic).
"""

import json
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from urllib.parse import urlsplit

here = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(here.parents[1] / "spaces"))
sys.path.insert(0, str(here.parents[1] / "phone_home"))
sys.path.insert(0, str(here.parents[1]))
from lt_test_env import extra_browser_args  # noqa: E402
from spaces_macos import Session, browser_pid, call, free_port, wait_for_exit  # noqa: E402
from netlog_requests import (INTERNAL_SCHEMES, NETWORK_EVENT_TYPES,  # noqa: E402
                             NetLogError, _describe, _parse)

INTERNALS = "chrome://lt-command-bar-internals/"
WORDS = ("g", "gi", "git", "github", "example.com", "https://example.org/x",
         "lt command bar privacy", "weather tomorrow")
CONTROL_WORD = "example.com"
TAIL = 5            # seconds counted after Esc
MEMORY_LIMIT_KB = 5120
DNS_TYPES = {"HOST_RESOLVER_MANAGER_REQUEST", "HOST_RESOLVER_DNS_TASK",
             "HOST_RESOLVER_SYSTEM_TASK", "DNS_TRANSACTION"}


class NotRun(Exception):
    """The test itself could not run."""


def page(s, query=""):
    """Loads the debug page with `query` in the tab chromedriver last talked
    to, without activating it, and returns its JSON. The tab is left on the
    plain address (an action in the address runs again on reload)."""
    call("POST", f"{s.url}/url", {"url": INTERNALS + query})
    text = call("POST", f"{s.url}/execute/sync",
                {"script": "return document.body.innerText;", "args": []})
    if query:
        call("POST", f"{s.url}/url", {"url": INTERNALS})
    try:
        return json.loads(text)
    except ValueError:
        return None


def start(base, binary, profile, extra):
    """A Session like spaces_macos.Session, but with chromedriver's
    --disable-background-networking default left out."""
    options = {
        "binary": str(binary),
        "args": [f"--user-data-dir={profile}", "--use-mock-keychain", "--no-first-run", *extra,
                 *extra_browser_args()],
        "excludeSwitches": ["disable-background-networking"]}
    caps = {"capabilities": {"alwaysMatch": {"goog:chromeOptions": options}}}
    s = Session.__new__(Session)
    s.base = base
    s.sid = call("POST", f"{base}/session", caps)["sessionId"]
    s.url = f"{base}/session/{s.sid}"
    return s


def profile_pids(profile):
    out = subprocess.run(["pgrep", "-f", f"user-data-dir={profile}"],
                         capture_output=True, text=True).stdout
    return [int(p) for p in out.split()]


class SocketSampler:
    """Samples `lsof -i` for the profile's processes every 2 s. Each line is
    kept with the time of its sample."""

    def __init__(self, profile):
        self.profile = profile
        self.samples = 0
        self.times = []          # when each complete sample was taken
        self.lines = []          # (time, "command type name state")
        self.error = None        # an exception that stopped the sampling
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        try:
            while not self.stop.is_set():
                now = time.time()
                pids = profile_pids(self.profile)
                if pids:
                    # One lsof for all processes, so a sample stays short. It
                    # exits 1 when they hold no sockets, the normal case.
                    out = subprocess.run(
                        ["lsof", "-nP", "-a", "-p", ",".join(map(str, pids)), "-i"],
                        capture_output=True, text=True).stdout
                    for line in out.splitlines()[1:]:
                        f = line.split()
                        self.lines.append((now, " ".join([f[0], *f[7:]])))
                self.samples += 1
                self.times.append(now)
                # Every 2 s from the start of the last sample, not 2 s after it.
                self.stop.wait(max(0.0, now + 2 - time.time()))
        except Exception as e:  # a sampler that died would pass silently
            self.error = e


def devtools_port(profile):
    try:
        return int((profile / "DevToolsActivePort").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def is_devtools(line, port):
    """A socket of chromedriver's DevTools connection: every address in it is
    the loopback address with the DevTools port, or the other end of it."""
    if port is None:
        return False
    name = line.split(" ", 2)[2] if line.count(" ") >= 2 else ""
    ends = name.split(" ")[0].split("->")
    loopback = all(e.startswith(("127.0.0.1:", "[::1]:", "localhost:")) for e in ends)
    return loopback and any(e.rsplit(":", 1)[-1] == str(port) for e in ends)


def netlog_events(path):
    """The network log's outbound events as (unix ms, kind, description,
    source id), kind being request, dns or connection, and the number of
    events in the log. The same rules as
    netlog_requests.outbound_requests (internal schemes are not requests),
    but every event is kept with its time."""
    with open(path, encoding="utf-8") as f:
        data, repaired = _parse(f.read())
    if repaired:
        raise NetLogError("network log is incomplete (the browser did not finish writing it)")
    try:
        constants = data["constants"]
        types = constants["logEventTypes"]
        start_job = types["URL_REQUEST_START_JOB"]
        offset = int(constants["timeTickOffset"])
        events = data["events"]
    except (KeyError, TypeError, ValueError):
        raise NetLogError("network log has no event types, time offset or events")
    if not events:
        raise NetLogError("network log contains no events")
    network = {types[n]: n for n in NETWORK_EVENT_TYPES if n in types}
    found = []
    for e in events:
        if not isinstance(e, dict):
            continue
        when = int(e.get("time", 0)) + offset
        if e.get("type") in network:
            name = network[e["type"]]
            kind = "dns" if name in DNS_TYPES else "connection"
            found.append((when, kind, f"{name} {_describe(e.get('params'))}".rstrip(),
                          (e.get("source") or {}).get("id")))
        elif e.get("type") == start_job:
            params = e.get("params")
            url = params.get("url") if isinstance(params, dict) else None
            if url and urlsplit(url).scheme.lower() not in INTERNAL_SCHEMES:
                found.append((when, "request", url, (e.get("source") or {}).get("id")))
    return found, len(events)


def summary(events, sockets, label):
    """Prints and returns counts: requests, DNS lookups, connections (distinct
    net log sources) and sockets (distinct lsof lines)."""
    counts = {}
    for kind in ("request", "dns", "connection"):
        mine = [e for e in events if e[1] == kind]
        counts[kind] = len({(e[3], e[2]) for e in mine})
    counts["socket"] = len(set(sockets))
    print(f"{label}: {counts['request']} requests, {counts['dns']} DNS lookups, "
          f"{counts['connection']} connections, {counts['socket']} sockets")
    seen = []
    for _, kind, what, _ in events:
        if (kind, what) not in seen:
            seen.append((kind, what))
    for kind, what in seen:
        print(f"     {kind:10} {what}")
    for line in sorted(set(sockets)):
        print(f"     socket     {line}")
    return counts


def network_run(base, binary, work, control):
    profile = work / "profile"
    netlog = work / "netlog.json"
    s = start(base, binary, profile, ("--lt-test-actions", f"--log-net-log={netlog}"))
    sampler = SocketSampler(profile)
    sampler.thread.start()
    run_start = time.time()
    try:
        pid = browser_pid(profile)
        if pid is None:
            raise NotRun("the browser process was not found")
        command = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)],
                                 capture_output=True, text=True).stdout
        if "disable-background-networking" in command:
            raise NotRun("the browser was started with --disable-background-networking")
        s.use(s.handles()[0])
        st = page(s)
        if not st or st.get("test_actions") is not True:
            raise NotRun(f"the debug page does not run test actions: {st}")
        time.sleep(5)      # let start-up settle; it is counted in the whole run only

        window_start = time.time()
        st = page(s, "?open=new")
        if not st or st.get("open") is not True:
            raise NotRun(f"?open=new did not open the bar: {st}")
        for word in WORDS:
            st = page(s, "?type=" + urllib.parse.quote(word, safe=""))
            if not st or st.get("text") != word:
                raise NotRun(f"typing {word!r} did not reach the bar: {st}")
            print(f"typed {word!r}: {len(st.get('rows', []))} rows")
            time.sleep(2)
            if control and word == CONTROL_WORD:
                st = page(s, "?key=enter")
                print(f"control: Enter on {word!r}: {st.get('action') if st else st}")
                time.sleep(5)
                break
        st = page(s, "?key=esc")
        if not st or st.get("open"):
            raise NotRun(f"Esc did not close the bar: {st}")
        time.sleep(TAIL)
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
    # One sample every 2 s (plus lsof's own time): fewer than this inside the
    # window means the sampler stalled and could have missed sockets.
    in_window = sum(1 for t in sampler.times if window_start <= t <= window_end)
    needed = int((window_end - window_start) / 2) - 1
    if in_window < needed:
        raise NotRun(f"only {in_window} socket samples in the window, at least {needed} needed")
    events, log_size = netlog_events(netlog)
    print(f"network log: {log_size} events; DevTools port {dport}; {sampler.samples} socket samples "
          f"({in_window} in the window, at least {needed} needed); "
          f"window {window_end - window_start:.0f} s of {run_end - run_start:.0f} s")
    devtools = sorted({l for _, l in sampler.lines if is_devtools(l, dport)})
    if devtools:
        print(f"left out (chromedriver's DevTools connection on port {dport}):")
        for line in devtools:
            print(f"     {line}")
    sockets = [(t, l) for t, l in sampler.lines if not is_devtools(l, dport)]
    lo, hi = window_start * 1000, window_end * 1000
    whole = summary(events, [l for _, l in sockets], "whole run")
    window = summary([e for e in events if lo <= e[0] <= hi],
                     [l for t, l in sockets if window_start <= t <= window_end],
                     "typing window")
    used = any(window.values())
    if control:
        hit = any("example.com" in e[2] for e in events
                  if lo <= e[0] <= hi and e[1] in ("request", "dns"))
        print(f"control: example.com among the window's requests or DNS lookups: {hit}")
        if used and hit:
            print("FAIL: the browser used the network (expected for --control)")
            return 1
        print("ERROR: control saw no traffic — test is broken")
        return 2
    if used:
        print("FAIL: the browser used the network while typing in the bar")
        return 1
    print(f"PASS: no requests, DNS lookups, connections or sockets while typing "
          f"({whole['request']} requests, {whole['dns']} DNS, {whole['connection']} "
          f"connections, {whole['socket']} sockets in the whole run)")
    return 0


def rss_kb(pid):
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.strip():
        raise NotRun("the browser exited during the test")
    return int(out.stdout.split()[0])


def memory_run(base, binary, work):
    profile = work / "profile"
    s = start(base, binary, profile, ("--lt-test-actions",))
    try:
        pid = browser_pid(profile)
        if pid is None:
            raise NotRun("the browser process was not found")
        s.use(s.handles()[0])
        st = page(s)
        if not st or st.get("test_actions") is not True:
            raise NotRun(f"the debug page does not run test actions: {st}")

        def once(word=None):
            st = page(s, "?open=new")
            if not st or st.get("open") is not True:
                raise NotRun(f"?open=new did not open the bar: {st}")
            if word:
                st = page(s, "?type=" + word)
                if not st or st.get("text") != word:
                    raise NotRun(f"typing {word!r} did not reach the bar: {st}")
                time.sleep(1)
            st = page(s, "?key=esc")
            if not st or st.get("open"):
                raise NotRun(f"Esc did not close the bar: {st}")

        once()
        time.sleep(3)
        first = rss_kb(pid)
        for _ in range(20):
            once("git")
        time.sleep(3)
        second = rss_kb(pid)
    finally:
        try:
            s.quit()
        except RuntimeError:
            pass
        if not wait_for_exit(profile):
            subprocess.run(["pkill", "-9", "-f", f"user-data-dir={profile}"], check=False)
            raise NotRun("the browser did not quit")
    grew = second - first
    print(f"browser process RSS: {first} KB after one open/close, {second} KB after 20 more "
          f"(open, type git, Esc); {grew:+d} KB (limit +{MEMORY_LIMIT_KB} KB)")
    if grew <= MEMORY_LIMIT_KB:
        print("PASS: memory grew within the limit")
        return 0
    print("FAIL: memory grew more than the limit")
    return 1


def main(argv):
    flags = [a for a in argv[1:] if a.startswith("--")]
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2 or len(flags) > 1 or not set(flags) <= {"--control", "--memory"}:
        print(__doc__, file=sys.stderr)
        return 2
    app, driver = (pathlib.Path(p).resolve() for p in args)
    with open(app / "Contents" / "Info.plist", "rb") as f:
        binary = app / "Contents" / "MacOS" / plistlib.load(f)["CFBundleExecutable"]
    if subprocess.run(["pgrep", "-f", f"{app}/Contents/"], stdout=subprocess.DEVNULL).returncode == 0:
        print(f"no network: {app} is already running; quit it first", file=sys.stderr)
        return 2

    work = pathlib.Path(tempfile.mkdtemp(prefix="browserlt-command-bar-net-"))
    driver_proc = None
    try:
        dport = free_port()
        driver_proc = subprocess.Popen([str(driver), f"--port={dport}"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        base = f"http://127.0.0.1:{dport}"
        if "--memory" in flags:
            return memory_run(base, binary, work)
        return network_run(base, binary, work, "--control" in flags)
    except (NotRun, NetLogError, RuntimeError, OSError) as e:
        print(f"no network: the test could not run: {e}", file=sys.stderr)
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
