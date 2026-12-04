# Chrome Web Store installs and import from Dia

Short design. The owner asked for both before daily use (2026-12-03) and said
"just get started", so every choice below is Claude's call unless marked.

## Intent

The owner wants to stop using Dia and use LT Browser daily. Two things block it:
extensions cannot be installed from the Chrome Web Store, and nothing in Dia
comes over.

## What was found

- **Store:** ungoogled-chromium's domain substitution rewrites every Google
  address in the source (`chromewebstore.google.com` becomes
  `chromewebstore.9oo91e.qjz9zk`). So the real store page does not get the
  `webstorePrivate` API ("Add to Chrome" does nothing), and the CRX download URL
  (`clients2.google.com/service/update2/crx`) is fake. The store install
  downloads the CRX through the download manager (`WebstoreInstaller::StartDownload`),
  not through `ExtensionDownloader`, whose fetch loop ungoogled cut.
- **Dia** (Chromium-based, `~/Library/Application Support/Dia/User Data`, four
  profiles), file sizes only, no contents read:
  - `Bookmarks` about 1 KB per profile, `Login Data` 40 KB from October: close to
    empty.
  - `History` 0.2 to 117 MB: plain SQLite, readable.
  - `tabs.db` (Dia's tabs, pinned tabs, Spaces): encrypted, not SQLite. It cannot
    be read without Dia's key.
  - `Extensions/`: 3 to 5 per profile.
- LT's password manager already imports a CSV file
  (`components/password_manager/core/browser/import/`).

## Goals

1. "Add to Chrome" on the Chrome Web Store installs the extension, after
   Chromium's normal confirmation dialog.
2. Settings › Import bookmarks and settings lists each Dia profile ("Dia —
   <profile name>") and imports its history and bookmarks.
3. The same import adds a bookmarks folder "Extensions from Dia" with one Chrome
   Web Store link per extension that profile had, so they can be reinstalled in
   a few clicks.

## Non-goals

- Dia's tabs, pinned tabs and Spaces (encrypted, see above).
- Passwords and logged-in sessions: these are tied to Dia's keychain key. LT
  will not ask for that key. Passwords go through Dia's own export (if Dia
  offers one; the owner checks) and LT's existing CSV import.
- Extension updates. They stay off (spec section 6, patch 0008). Store-installed
  extensions do not update on this base, not even with the manual button,
  because ungoogled cut `ExtensionDownloader`'s fetch loop. Issue #18 keeps that
  open; this change says so, it does not fix it.

## Anti-goals

- Any request to Google the user did not cause. A fresh profile that never
  opens the store must send nothing new (phone-home gate).
- An extension able to script the store page. Restoring the store origin must
  restore Chromium's protections for it too.
- Reading Dia data before the user opens the import dialog. Opening it reads
  only Dia's `Local State` (profile names) and checks that the profile folders
  exist; history, bookmarks and extensions are read when the user imports.

## Approaches considered

- **Store:** (a) restore the real store addresses where the install needs them
  (chosen); (b) ship the third-party "Chromium Web Store" helper extension
  (an extra dependency that installs outside the store's own flow); (c) tell
  users to use the `extension-mime-request-handling` flag and drag CRX files
  (works today, poor for daily use).
- **Dia:** (a) a new importer in Chromium's import framework, next to Safari and
  Firefox (chosen, it is where a user looks and it brings history);
  (b) a script that turns Dia's bookmarks into an HTML file for the existing
  importer (brings nothing: the bookmarks are empty); (c) a general "any
  Chromium browser" importer (more than needed now; Arc import #27 can grow
  from this one).

## Decisions (Claude's calls)

- Two patches, so the store fix can ship without the import:
  `0018-webstore-install.patch` and `0019-import-from-dia.patch`.
- Store addresses restored: the store's base URLs (old and new store), the CRX
  update URL, the `webstorePrivate` and `management` API matches in
  `extensions/common/api/_api_features.json`, and the store's dedicated process
  (the hunk `disable-webstore-urls.patch` removed). Left substituted: the store
  API URL used by `cws_info_service` (background metadata checks) and every
  other Google address.
- The update cuts of ungoogled and 0008 stay as they are.
- The Dia importer runs in the utility process like Firefox's. It copies
  `History` to a temporary file before reading (Dia may hold it open), reads
  `urls` (url, title, visit_count, typed_count, last_visit_time), and reads
  `Bookmarks` (JSON). Extension names come from each extension's
  `manifest.json` `name`; a localised `__MSG_…__` name falls back to the
  extension ID.
- Tests use a made-up Dia profile in a temporary folder, found through a test
  switch. They never read the owner's Dia data or write to the owner's LT
  profile. The owner runs the real import.
- The live store test (it downloads a real extension from Google) is opt-in and
  is run only after the owner's OK.

## Verification

- Store: on the real store page the API is present; an installation completes
  (live, opt-in, owner OK); an unpacked test extension with a content script
  for all URLs does not run on the store page; the phone-home and extension
  update tests still show no new requests.
- Dia: the import dialog lists the fake profiles by name; after importing one,
  its history entries and bookmarks are in LT, with the "Extensions from Dia"
  folder holding one store link per extension.
