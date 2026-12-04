# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Builds a made-up Dia user data folder for tests/import/dia_import_macos.py.

Dia is Chromium-based; its user data folder looks like Chromium's: a
"Local State" naming the profile folders, and per profile "History" (SQLite,
Chromium's `urls` table), "Bookmarks" (JSON) and "Extensions/<id>/<version>_0/
manifest.json". Nothing here is read from a real Dia installation.

    Default     "Work"      History (two visible rows, one hidden), Bookmarks
                            (bar link, nested folder, other link), Extensions
                            (one plain name with two versions, one __MSG_ name,
                            one Chromium component extension, one folder that
                            is no extension ID)
    Profile 2   "Personal"  History caught in the middle of a commit: the file
                            holds pages of an unfinished transaction, and
                            History-journal (a hot journal) the originals.
                            Read without the journal it shows rows that were
                            never committed.
    Profile 3   (no name)   Preferences only: no History, no Bookmarks
    Profile 10  "Travel"    empty folder
    Profile 4   "Gone"      in Local State, but its folder does not exist
    Profile 5   "Temp"      info_cache says is_ephemeral: true (folder exists)
    Profile 6   "Hidden"    info_cache says is_omitted_from_profile_list: true
                            (folder exists)

`profiles_order` lists Default, Profile 2, Profile 3, Profile 10, Profile 4,
Profile 5, Profile 6.
Sorted by folder name they would be Default, Profile 10, Profile 2, Profile 3,
so the order in the import dialog tells whether `profiles_order` was used.

Usage as a script: dia_fixture.py <folder>  (the folder must not exist).
"""

import json
import pathlib
import shutil
import sqlite3
import sys
import time

# Chromium times: microseconds since 1601-01-01 UTC.
_EPOCH_DELTA_S = 11644473600


def chromium_time(unix_seconds):
    return int((unix_seconds + _EPOCH_DELTA_S) * 1_000_000)


PROFILES_ORDER = ["Default", "Profile 2", "Profile 3", "Profile 10", "Profile 4",
                  "Profile 5", "Profile 6"]
INFO_CACHE = {
    "Default": {"name": "Work", "avatar_icon": "chrome://theme/IDR_PROFILE_AVATAR_26"},
    "Profile 2": {"name": "Personal", "avatar_icon": "chrome://theme/IDR_PROFILE_AVATAR_20"},
    "Profile 3": {"avatar_icon": "chrome://theme/IDR_PROFILE_AVATAR_0"},
    "Profile 10": {"name": "Travel"},
    "Profile 4": {"name": "Gone"},
    "Profile 5": {"name": "Temp", "is_ephemeral": True},
    "Profile 6": {"name": "Hidden", "is_omitted_from_profile_list": True},
}
# What the import dialog should list, in this order.
EXPECTED_ENTRIES = ["Dia — Work", "Dia — Personal", "Dia — Profile 3", "Dia — Travel"]
# What it should not list, and why.
ABSENT_ENTRIES = {
    "Dia — Gone": "its folder does not exist",
    "Dia — Temp": "the profile is ephemeral",
    "Dia — Hidden": "the profile is omitted from the profile list",
}

# History rows of Default: (url, title, visit_count, typed_count, hours ago, hidden)
HISTORY_ROWS = [
    ("https://example.org/dia-work-one", "Dia work one", 3, 1, 2, 0),
    ("https://example.com/dia-work-two", "Dia work two", 1, 0, 26, 0),
    ("https://example.net/dia-hidden-frame", "Dia hidden frame", 1, 0, 3, 1),
]
VISIBLE_HISTORY = {url: title for url, title, *_rest, hidden in HISTORY_ROWS if not hidden}
HIDDEN_HISTORY = [url for url, *_rest, hidden in HISTORY_ROWS if hidden]

# Profile 2's committed rows, and what its unfinished transaction wrote.
TORN_COMMITTED = {
    "https://example.org/dia-personal-one": "Dia personal one",
    "https://example.org/dia-personal-two": "Dia personal two",
}
TORN_UNCOMMITTED_TITLE = "Dia uncommitted title"
TORN_UNCOMMITTED_URL_PREFIX = "https://example.org/dia-uncommitted-"

BAR_LINK = ("Dia bar link", "https://example.org/dia-bar")
DEEP_LINK = ("Dia deep link", "https://example.org/dia-deep")
OTHER_LINK = ("Dia other link", "https://example.org/dia-other")
NESTED_FOLDERS = ["Dia Projects", "Dia Nested"]   # bar > Dia Projects > Dia Nested > DEEP_LINK

STORE = "https://chromewebstore.google.com/detail/"
EXT_PLAIN = "cjpalhdlnbpafiamejdnhcphjbkeiagm"     # name from the highest version
EXT_MSG = "aapbdbdomjkkjkaonfhkkikfgjllcleb"       # __MSG_appName__ -> named by ID
EXT_COMPONENT = "mhjfbmdgcfjbbpaeojofohoefgiehjai"  # Chromium's PDF viewer: skipped
# What "Extensions from Dia" should hold: title -> URL.
EXPECTED_EXTENSION_LINKS = {
    "Dia Test Blocker": STORE + EXT_PLAIN,
    EXT_MSG: STORE + EXT_MSG,
}

_URLS_SCHEMA = (
    "CREATE TABLE urls(id INTEGER PRIMARY KEY AUTOINCREMENT,url LONGVARCHAR,"
    "title LONGVARCHAR,visit_count INTEGER DEFAULT 0 NOT NULL,"
    "typed_count INTEGER DEFAULT 0 NOT NULL,last_visit_time INTEGER NOT NULL,"
    "hidden INTEGER DEFAULT 0 NOT NULL)")
_VISITS_SCHEMA = (
    "CREATE TABLE visits(id INTEGER PRIMARY KEY AUTOINCREMENT,url INTEGER NOT NULL,"
    "visit_time INTEGER NOT NULL,from_visit INTEGER,transition INTEGER DEFAULT 0 NOT NULL,"
    "segment_id INTEGER,visit_duration INTEGER DEFAULT 0 NOT NULL)")


def _history(path, now):
    con = sqlite3.connect(path)
    try:
        con.execute("CREATE TABLE meta(key LONGVARCHAR NOT NULL UNIQUE PRIMARY KEY, value LONGVARCHAR)")
        con.executemany("INSERT INTO meta VALUES (?, ?)", [("version", "70"),
                                                           ("last_compatible_version", "16")])
        con.execute(_URLS_SCHEMA)
        con.execute(_VISITS_SCHEMA)
        for url, title, visits, typed, hours_ago, hidden in HISTORY_ROWS:
            when = chromium_time(now - hours_ago * 3600)
            cur = con.execute("INSERT INTO urls(url, title, visit_count, typed_count, "
                              "last_visit_time, hidden) VALUES (?, ?, ?, ?, ?, ?)",
                              (url, title, visits, typed, when, hidden))
            con.execute("INSERT INTO visits(url, visit_time, transition) VALUES (?, ?, ?)",
                        (cur.lastrowid, when, 0x30000000 | (1 if typed else 0)))
        con.commit()
    finally:
        con.close()


def _torn_history(folder, now):
    """Writes `folder`/History and `folder`/History-journal as a crash (or a
    copy) in the middle of a commit leaves them: SQLite has written changed
    pages into History, and the journal holds the originals. Returns True
    when History really holds uncommitted pages."""
    work = folder / "build-torn"
    work.mkdir()
    db = work / "History"
    con = sqlite3.connect(db)
    con.execute(_URLS_SCHEMA)
    for i, (url, title) in enumerate(TORN_COMMITTED.items()):
        con.execute("INSERT INTO urls(url, title, visit_count, typed_count, last_visit_time) "
                    "VALUES (?, ?, 1, 0, ?)", (url, title, chromium_time(now - (i + 1) * 3600)))
    con.commit()
    con.close()
    committed = db.read_bytes()

    con = sqlite3.connect(db, isolation_level=None)
    con.execute("PRAGMA journal_mode=DELETE")
    con.execute("PRAGMA cache_size=1")   # spill changed pages into the file before the commit
    con.execute("BEGIN")
    con.execute("UPDATE urls SET title = ?", (TORN_UNCOMMITTED_TITLE,))
    for i in range(400):
        con.execute("INSERT INTO urls(url, title, visit_count, typed_count, last_visit_time) "
                    "VALUES (?, ?, 1, 0, ?)",
                    (f"{TORN_UNCOMMITTED_URL_PREFIX}{i}", "x" * 500, chromium_time(now)))
    # The state of the files now, mid-transaction.
    (folder / "History").write_bytes(db.read_bytes())
    (folder / "History-journal").write_bytes((work / "History-journal").read_bytes())
    con.execute("ROLLBACK")
    con.close()
    shutil.rmtree(work)
    return (folder / "History").read_bytes()[:len(committed)] != committed


def _node_url(name, url, now, node_id):
    return {"date_added": str(chromium_time(now - 86400)), "guid": f"00000000-0000-4000-8000-{node_id:012d}",
            "id": str(node_id), "name": name, "type": "url", "url": url}


def _node_folder(name, children, now, node_id):
    return {"children": children, "date_added": str(chromium_time(now - 86400)),
            "date_modified": "0", "guid": f"00000000-0000-4000-8000-{node_id:012d}",
            "id": str(node_id), "name": name, "type": "folder"}


def _bookmarks(path, now):
    deep = _node_folder(NESTED_FOLDERS[1], [_node_url(*DEEP_LINK, now, 7)], now, 6)
    projects = _node_folder(NESTED_FOLDERS[0], [deep], now, 5)
    roots = {
        "bookmark_bar": _node_folder("Bookmarks bar", [_node_url(*BAR_LINK, now, 4), projects], now, 1),
        "other": _node_folder("Other bookmarks", [_node_url(*OTHER_LINK, now, 8)], now, 2),
        "synced": _node_folder("Mobile bookmarks", [], now, 3),
    }
    path.write_text(json.dumps({"checksum": "0" * 32, "roots": roots, "version": 1}, indent=3))


def _extension(profile, ext_id, version, manifest):
    folder = profile / "Extensions" / ext_id / f"{version}_0"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2))


def build(root):
    """Writes the fixture into `root` (created; must not exist) and returns
    the user data folder to pass with --browserlt-dia-user-data-dir."""
    root = pathlib.Path(root)
    root.mkdir(parents=True)
    now = time.time()
    (root / "Local State").write_text(json.dumps({
        "profile": {"info_cache": INFO_CACHE, "profiles_order": PROFILES_ORDER,
                    "last_used": "Default"},
    }, indent=2))

    work = root / "Default"
    work.mkdir()
    (work / "Preferences").write_text("{}")
    _history(work / "History", now)
    _bookmarks(work / "Bookmarks", now)
    # Numeric version order: 1.10.0 is newer than 1.9.0 (text order says otherwise).
    _extension(work, EXT_PLAIN, "1.9.0", {"name": "Old Blocker Name", "version": "1.9.0",
                                          "manifest_version": 3})
    _extension(work, EXT_PLAIN, "1.10.0", {"name": "Dia Test Blocker", "version": "1.10.0",
                                           "manifest_version": 3})
    _extension(work, EXT_MSG, "2.0.13", {"name": "__MSG_appName__", "default_locale": "en",
                                         "version": "2.0.13", "manifest_version": 3})
    _extension(work, EXT_COMPONENT, "1", {"name": "Chromium PDF Viewer", "version": "1",
                                          "manifest_version": 2})
    (work / "Extensions" / "Temp").mkdir()

    for folder in ("Profile 2", "Profile 3"):
        (root / folder).mkdir()
        (root / folder / "Preferences").write_text("{}")
    if not _torn_history(root / "Profile 2", now):
        raise RuntimeError("the fixture's torn History holds no uncommitted pages")
    for folder in ("Profile 10", "Profile 5", "Profile 6"):
        (root / folder).mkdir()
    return root


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    print(build(sys.argv[1]))
