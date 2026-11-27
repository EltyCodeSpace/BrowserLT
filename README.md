# BrowserLT

An open-source desktop browser built on Chromium, with Arc's way of working,
low memory use and no data sent to third parties.

**Status: design stage. There is nothing to download or build yet.**

## Why

Arc shuts down on 22 December 2026. BrowserLT keeps the parts of Arc people
relied on (sidebar, Spaces, command bar, Split View, Peek and more) and adds
two rules Arc did not have:

- **Low memory.** Background tabs sleep on a timer, the interface adds no
  extra processes, and ad and tracker blocking is built in.
- **Nothing leaves your machine.** No account, no telemetry, no Google
  services. A fresh install with no page open makes no network requests other
  than an update check you can turn off. The test for this lives in the
  repository so anyone can repeat it.

## How it is built

BrowserLT is a fork of Chromium kept as a patch set: this repository holds
patches, new source files and build scripts, and Chromium's own source is
downloaded at a pinned version. Everything we add is C++, the language
Chromium is written in.

Targets: macOS (Intel and Apple Silicon), Windows (x64 and ARM64), Linux
(Ubuntu and Debian first).

The full design is in
[docs/superpowers/specs/2026-11-27-browserlt-design.md](docs/superpowers/specs/2026-11-27-browserlt-design.md).

## Roadmap

| Phase | Contents |
|---|---|
| 0 | Prove the fork: build, measure memory, test for zero background requests, rehearse an upstream update |
| 1 | Core: rebrand, de-Googling, sidebar, Spaces, command bar, sleeping tabs, blocking, updater |
| 2 | Arc navigation: Split View, Folders, Peek, little window, link routing, auto-archive, import from Arc |
| 3 | Extras: Boosts, Notes and Easels, rule-based tidying, export and import |
| Later | Sync through a self-hosted server with end-to-end encryption |

## Not planned

- DRM video such as Netflix (needs a Widevine licence from Google)
- AI features that call an external service
- Accounts

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: see
[SECURITY.md](SECURITY.md).

## Licence

BrowserLT's own code is licensed under the [Mozilla Public License 2.0](LICENSE).
Chromium and other third-party code keep their own licences.
