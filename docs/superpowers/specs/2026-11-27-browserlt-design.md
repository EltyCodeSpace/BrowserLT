# BrowserLT design

Date: 2026-11-27
Status: draft, awaiting approval (revised: approach B chosen)

## 1. Intent

Arc shuts down on 22 December 2026. BrowserLT is an open-source desktop browser
that keeps Arc's way of working (sidebar, Spaces, command bar and the rest of
its feature set) while fixing two things Arc did not do:

- it uses as little RAM as a Chromium-based browser can;
- it sends no data to third parties.

Decided by the project owner:

- It must be built on Chromium.
- **Approach B: BrowserLT is a fork of Chromium itself**, not a separate shell
  around an embedded engine (section 3).
- RAM usage as low as possible.
- All Arc features listed in section 4 are wanted.
- No data to third parties.
- Sync between devices comes later, not in the first version.
- Targets: macOS (Intel and Apple Silicon), Windows (x64 and ARM64), Linux.
- Linux: Ubuntu and Debian first.
- Open-source project on GitHub. Licence for the project's own code: MPL-2.0.

Claude's calls, put to the project owner and not answered (correct them if wrong):

- Arc's shutdown date is not a deadline; Phase 0 runs in full first.
- Linux ships as a `.deb` package for x64, tested on the current Ubuntu LTS
  and Debian stable; other distributions and Linux ARM64 come later.

## 2. Goals, non-goals, anti-goals

Goals

- A daily-driver browser: any site that works in Chrome works the same,
  including Chrome extensions.
- Measurably less RAM than Chrome with the same tabs open (target set in
  Phase 0).
- Zero network requests that the user did not cause (test in section 7).
- One patch set for all targets.

Non-goals (this design)

- Sync, accounts, mobile apps.
- DRM video (Netflix and similar). It needs a Widevine licence from Google.
- AI features that need a model.
- App-store listings, marketing site, paid support.

Anti-goals (it has failed if)

- Any build contacts Google, the project or an analytics service without the
  user asking.
- BrowserLT falls more than one Chromium stable release behind, because then
  users run a browser with publicly known security holes.
- Our changes are spread so widely through Chromium that each upstream release
  takes weeks to absorb.

## 3. Approaches

| | Approach | For | Against |
|---|---|---|---|
| A | Rust shell + CEF (embedded Chromium) | Small team can maintain it; no Chromium builds | Only part of the extension API; every browser basic (downloads, history, prompts) built by hand |
| **B** | **Fork Chromium (as Brave, Vivaldi, Helium do)** | Full extension support; all browser basics already exist; native UI with no extra process; Memory Saver and Chrome's new vertical tabs to build on; codecs under our control | All work is C++ in Chromium's codebase; each target needs a multi-hour build on a large machine; an upstream release roughly every four weeks must be absorbed |
| C | Rust shell + system webview | Tiny | Not Chromium on macOS/Linux; ruled out |
| D | Servo | Pure Rust | Not Chromium; ruled out |

Picked by the project owner: **B**. Claude had recommended A on maintenance cost; that cost
is now the project's main risk and is handled in sections 5 and 8.

How the fork is kept (Claude's call):

| | Way | Trade-off |
|---|---|---|
| **B1** | **Patch set**: our repository holds patches, new source files and build scripts; Chromium's source is downloaded at a pinned version and the patches applied. This is how ungoogled-chromium and Helium work | Small repository; an upstream update means re-applying patches and fixing the ones that no longer fit |
| B2 | Hard fork: a full copy of Chromium's git history with our commits on top | Simple to edit; a multi-gigabyte repository and merge conflicts every release |
| B3 | Fork an existing fork (Brave, Helium) | Much already done; we inherit their decisions, release timing and licence |

Picked: **B1**, with ungoogled-chromium's patch set as the first layer (it
already removes most Google traffic), subject to a licence check in Phase 0.

## 4. Features

All state is stored locally. "Base" says what Chromium already gives us.

| Feature | Behaviour | Base in Chromium | Phase |
|---|---|---|---|
| Rebrand | Name, icons, no Google branding or sign-in | none | 1 |
| De-Googling | Section 6 | ungoogled-chromium patches | 1 |
| Sidebar | Vertical list: favourites, pinned tabs, today's tabs. Collapsible | Chrome's native vertical tabs (shipped 2026) | 1 |
| Spaces | Separate workspaces with own pinned tabs, today tabs and colour, switchable inside one window. Separate cookies per Space is the goal; see risk in section 5 | tab groups, profiles | 1 |
| Command bar | One keyboard launcher: URL, search, switch tab, run action. Suggestions only from local history, bookmarks and open tabs | omnibox, commander | 1 |
| Sleeping tabs | Background tabs unloaded after a set idle time, on a timer and not only under memory pressure. Pinned and audio tabs exempt | Memory Saver / tab discarding | 1 |
| Ad and tracker blocking | Built in, lists stored locally | Chromium's own request-filtering components (subresource filter, declarative rules engine); which one is decided in Phase 0 | 1 |
| Browser basics | Downloads, history, find-in-page, permission prompts, print, devtools, bookmark import | all present | 1 (free) |
| Extensions | Chrome extensions work; see section 6 for store traffic | present | 1 |
| Split View | Two to four tabs side by side | Chrome's split view | 2 |
| Folders | Group pinned tabs inside a Space | tab groups | 2 |
| Peek | Shift-click opens a link in an overlay; can be promoted to a tab | link preview code | 2 |
| Little window | Small chrome-less window for links from other apps; closes itself after a set time | app/popup windows | 2 |
| Link routing | Rules: URL pattern to Space | none | 2 |
| Auto-archive | Unpinned tabs closed after a set time, kept in a searchable archive | history, recently closed | 2 |
| Import from Arc | Spaces, pinned tabs and folders from Arc's local data | Chrome importers | 2 |
| Boosts | Per-site custom CSS and JS, stored locally | user scripts API | 3 |
| Notes and Easels | Local notes and a simple canvas, saved as files | none | 3 |
| Tidy tabs / downloads | Rule-based only (site, Space, age). No model | tab organisation UI | 3 |
| Share a Space or Folder | Export to and import from a file | none | 3 |

Dropped from Arc: account sign-in, cloud-hosted sharing, cloud notes, AI
features that call an external service.

## 5. Architecture

- **Repository:** patches (grouped by feature, each small and documented),
  new source files, build scripts, the pinned Chromium version, tests, docs.
  No Chromium source is stored in it.
- **Language:** C++, the language Chromium is written in, for everything we
  add. the project owner dropped Rust as a requirement once approach B was chosen, so the
  project writes no Rust of its own. (Chromium's build already includes a
  Rust toolchain for its own components; that is unaffected.)
- **Keep patches shallow:** new behaviour goes in our own files and
  directories; patches to Chromium files only add a hook that calls into
  them. This is what keeps upstream updates cheap (third anti-goal).
- **Spaces and cookies (largest design risk):** Chromium ties a window to one
  profile. Arc showed Spaces with different logins in one window because it
  had its own shell. Options, to be decided in Phase 0: (1) per-Space storage
  partitions inside one profile (like Firefox containers); (2) Spaces share
  cookies, and a Space can optionally be bound to a separate profile that
  opens its own window. Fallback is (2).
- **Process model:** Chromium's own. Site isolation is not weakened to save
  memory.
- **Memory work:** timer-based tab sleeping, no extra UI processes, built-in
  blocking (lighter pages), unused Chromium background services removed,
  optional per-site process sharing only where Chromium already allows it.
- **Codecs:** H.264/AAC are enabled in our own build so calls and MP4 video
  work. These formats are patent-encumbered; whether Elty may distribute them
  is a legal point for the project owner (section 10).
- **Builds:** each target needs roughly 100 GB of disk, 32 GB of RAM and
  2 to 8 hours. Standard free GitHub runners are assumed too small; builds run
  on self-hosted or paid large runners, triggered from GitHub Actions, and are
  published as GitHub Releases. macOS builds both CPU types on a Mac; Windows
  ARM64 is cross-built on Windows x64; Linux produces a `.deb`.
- **Upstream updates:** a scheduled job detects each new Chromium stable
  release, re-applies the patch set, reports which patches fail, and on
  success builds and runs both release gates. A maintainer fixes failed
  patches and tags the release. Target: release within 7 days of upstream.
- **Updates and lists:** the in-app update check and filter-list downloads go
  to one project-controlled domain (which may redirect to GitHub Releases).
  Updates are signed and verified. The check can be turned off. The project
  domain, and GitHub behind it, see the IP address of a browser that checks.
- **Code signing:** Apple Developer ID with notarisation and a Windows
  code-signing certificate, held by Elty.
- **Open source:** MPL-2.0 for our files; Chromium and ungoogled-chromium
  parts keep their BSD licences; third-party notices, contributing guide and
  security policy in the repository.

## 6. Privacy rules

- No telemetry, crash upload, account or analytics code.
- Google services removed or disabled: Safe Browsing, component updater,
  field trials, spell-check downloads, search suggestions, network
  prediction, translate, sign-in, sync, metrics.
- Safe Browsing is replaced by local phishing/malware blocklists.
- Default search engine is chosen at first run; no suggestions are fetched.
- **Extensions:** installing from the Chrome Web Store is something the user
  does, so that request is allowed. Automatic extension update checks contact
  Google in the background; they are off by default, with a manual "check for
  updates" button and an opt-in setting. (Claude's call.)

## 7. Verification

- **Phone-home test (release gate):** fresh install, no extensions, start,
  wait 10 minutes with no page open, open and close settings. A packet capture
  must show zero outbound requests other than the update check. Run on each
  target. The script is in the repository so anyone can repeat it.
- **Memory test (release gate):** fixed set of 20 sites, measured after 5
  minutes idle, total resident memory of all processes, compared with Chrome
  on the same machine. Target agreed after Phase 0.
- Chromium's own test suites for the areas we patch; unit tests for our own
  modules; a UI smoke test per target.

## 8. Phases

**Phase 0: prove the fork (throwaway).**

1. Build Chromium with the ungoogled-chromium patch set, renamed, on one
   target (macOS Apple Silicon first, since that is the development machine).
2. Stand up the build for the other four targets; record time and cost per
   build and choose the runner setup.
3. Run the phone-home test; list the remaining requests and the patches
   needed.
4. Baseline RAM for the 20-site set; propose the memory target.
5. Decide the Spaces/cookies option (section 5) with a small experiment.
6. Rehearse one upstream update and record how long it takes.
7. Check the licence of everything we build on (ungoogled-chromium, filter
   lists) against MPL-2.0 distribution.
8. Choose the ad-blocking component and check it can hold full-size filter
   lists.

Outcome: findings note, build cost, go/no-go.

**Phase 1: core.** Rebrand, de-Googling, sidebar, Spaces, command bar,
sleeping tabs, blocking, updater, extensions policy, both release gates
passing, first public release.

**Phase 2: Arc navigation.** Split View, Folders, Peek, little window, link
routing, auto-archive, import from Arc.

**Phase 3: extras.** Boosts, Notes and Easels, rule-based tidying, export and
import.

**Later, separate design:** sync through a self-hosted server with end-to-end
encryption.

Each phase gets its own implementation plan.

## 9. Left to the builder

- Patch tooling and directory layout.
- Keyboard shortcuts (start from Arc's).
- Visual design of the sidebar, after a mockup round with the project owner.
- Default idle times for sleeping (proposal: 15 minutes) and auto-archive
  (proposal: 24 hours).

## 10. Open points for the project owner

1. Build machines: self-hosted hardware or paid cloud runners, and the budget.
2. Signing certificates: when Elty buys the Apple and Windows ones.
3. H.264/AAC: accept the patent-licence question, or ship without and lose
   Teams/Meet calls and most MP4 video.
4. Who maintains the monthly upstream update once the project is running.

## 11. Unverified facts this design leans on

- That standard GitHub-hosted runners cannot build Chromium (assumed from
  Chromium's stated requirements; runner specs not checked).
- ungoogled-chromium's current licence and how complete its patch set is.
- That per-Space storage partitions are feasible in current Chromium.
- The extent of Chrome's native vertical-tabs and split-view code we can
  build on.
- The format of Arc's local sidebar data.
- That Chromium's built-in filtering components can hold full-size ad-block
  lists.
