<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Phase 0 build notes: the unmodified ungoogled-chromium-macos build

Everything below is copied or derived from the submodule's own files at the pinned tag. "Not stated" means the files named do not say. Where a point is my reading of code rather than a quote, it says "inference". Date of all readings: 2026-11-27.

## Pinned version

| Item | Value |
|---|---|
| Submodule | `third_party/ungoogled-chromium-macos` |
| Tag | `157.0.8103.78` (annotated tag) |
| Commit | `84768e74ece113d9e68e5d774808afe6c3a8fbe6`, "Update to ungoogled-chromium 157.0.8103.78 (#379)", 2026-11-15 |
| Chromium version | `157.0.8103.78` (`ungoogled-chromium/chromium_version.txt`) |
| Nested submodule | `ungoogled-chromium` at `8c886dffc6ade39d8f7df5d64ace5a8824b455e1` (`157.0.8103.78-1`) |
| Revisions | `ungoogled-chromium/revision.txt` = 1, `revision.txt` = 1, so the package version is `157.0.8103.78-1.1` |

Why this tag: `origin/HEAD` points to `origin/master`, and `git describe --tags --abbrev=0 origin/HEAD` returned `157.0.8103.78`. That tag, the lightweight tag `157.0.8103.78-1.1` and `origin/master` all sit on the same commit, so it is the newest release and the tip of the default branch. The README recommends a tag over `master` (README.md:10).

## Status

APP_PATH=build/BrowserLT.app

`build/BrowserLT.app` is the BrowserLT build (upstream plus `patches/series`), produced by `scripts/build-macos.sh` on 2026-11-28 02:44. The unmodified upstream build from 02:15 is kept at `build/Chromium-upstream.app`. Both are git-ignored. See "Build record" at the end of this file for what it took.

Step 1 (full Xcode) is not done. Steps 7 to 9 (install, build, run) have not been started.

- build.sh deletes `out` on every run, so there is no resume: `rm -rf "$_src_dir/out" || true` at build.sh:54 (README.md:156-159 says to remove `build/src` after a failure).
- `go` is required and the README never names it: `retrieve_and_unpack_resource.py:415-417` raises "The Go executable is required but was not found in PATH". Not installed on this machine.
- `MACOS_AD_HOC_SIGNING=1` is needed without a Developer ID (README.md:133; sign_and_package_app.sh:3 and :32). This is my reading of the scripts, not run: the plain `./build.sh` should fail at the final signing step.

## (a) Dependency install commands

README.md has no single command. Section "Setting up the build environment" has these steps, quoted verbatim (README.md:75-82). The README numbers two of them "8".

```
75: 1. Install Python 3 via Homebrew: `brew install python@3.13` (Python 3.13 or earlier required for the depot_tools)
76: 2. Install `PySocks` and `httplib2` via `pip3`: `pip3 install PySocks httplib2`, note that you might need to use `--break-system-packages` if you don't want to use a dedicated Python environment for building Ungoogled-Chromium.
77: 3. Install Metal toolchain: `xcodebuild -downloadComponent MetalToolchain`
78: 4. Install Ninja via Homebrew: `brew install ninja`
79: 5. Install GNU coreutils and readline via Homebrew: `brew install coreutils readline`
80: 6. Unlink binutils to use the one provided with Xcode: `brew unlink binutils`
81: 7. Install Node.js via Homebrew: `brew install node`
82: 8. Install esbuild and tsc via Homebrew: `brew install esbuild typescript`
```

The commands, in order:

```sh
brew install python@3.13
pip3 install PySocks httplib2          # add --break-system-packages if not using a dedicated Python environment
xcodebuild -downloadComponent MetalToolchain
brew install ninja
brew install coreutils readline
brew unlink binutils
brew install node
brew install esbuild typescript
```

The README then says "Restart your terminal." (README.md:83).

All the `brew install` packages in one line (my concatenation, not in the README): `brew install python@3.13 ninja coreutils readline node esbuild typescript`.

`brew unlink binutils` was not run. I did not check what it prints when binutils is not installed (`brew list --versions binutils` shows it is not installed on this machine), so do not chain it with `&&` without testing.

Software requirements as listed (README.md:67-71): macOS 10.15+, Xcode 12, Homebrew, Perl (for creating a `.dmg` package), Node.js.

## (b) Build command for Apple Silicon

README.md:109-111:

```sh
./build.sh
```

The default architecture is arm64 (build.sh:44):

```
44: _arch=${1:-arm64}
```

On an Apple Silicon Mac this README form builds for arm64. README.md:113-117 gives `./build.sh x86_64` for the other architecture.

Signing: the README's ad-hoc form is (README.md:130-134):

```sh
MACOS_AD_HOC_SIGNING=1 ./build.sh
```

The plain `./build.sh` ends by calling `sign_and_package_app.sh` (build.sh:112). That script runs under `set -euo pipefail` (sign_and_package_app.sh:3) and signs with `"$MACOS_CERTIFICATE_NAME"` unless `MACOS_AD_HOC_SIGNING` is set (sign_and_package_app.sh:32). Inference, not run: without a Developer ID certificate in `MACOS_CERTIFICATE_NAME`, the plain form compiles for hours and then fails at the signing step with an unbound variable. For this project (no Apple Developer ID) the build command for Step 8 is therefore `MACOS_AD_HOC_SIGNING=1 ./build.sh`, run from `third_party/ungoogled-chromium-macos`. README.md:87 also says "First, ensure the Xcode application is open."

Options (build.sh:30-32 and README.md:119-128): `-d` reuses downloaded source archives, `-s SDK_PATH` picks a macOS SDK, `-h` prints usage. The README documents `-s` and `-h` but does not describe `-d`.

## (c) Where the output ends up

Stated by the README (README.md:138): "Once it's complete, a `.dmg` should appear in `build/`." The README does not name the `.app` path.

From the scripts:

```
build.sh:10:                 _src_dir="$_root_dir/build/src"
sign_and_package_app.sh:6:   _src_dir="${CHROMIUM_SRC_DIR:-$_root_dir/build/src}"
sign_and_package_app.sh:7:   _app="$_src_dir/out/Default/Chromium.app"
sign_and_package_app.sh:25:  _target_dmg="$_root_dir/build/ungoogled-chromium_${_chromium_version}-${_ungoogled_revision}.${_package_revision}_macos.dmg"
```

build.sh:112 sets `CHROMIUM_SRC_DIR="$_src_dir"`. Relative to the repo root, that gives:

- the app: `third_party/ungoogled-chromium-macos/build/src/out/Default/Chromium.app`
- the dmg: `third_party/ungoogled-chromium-macos/build/ungoogled-chromium_157.0.8103.78-1.1_macos.dmg`

The submodule's `.gitignore` lists `build/`, so none of this shows up as a change in the submodule. These are the expected paths; they are confirmed only once a build finishes.

## (d) Xcode and macOS versions the README requires

README.md:67-68 says "macOS 10.15+" and "Xcode 12". These look stale: the same README gives an example SDK path `MacOSX26.5.sdk` (README.md:122) and no other version. I did not find any other version statement in README.md or build.sh. Not stated: which Xcode or macOS version a current build needs. (Outside the two files you asked me to read, the git log has a commit "ci: Build with Xcode 26.5 in CI (#374)"; that is a hint, not a requirement.) The README also says the Metal toolchain must be installed (README.md:77).

## (e) What the build downloads, and from where

README.md and build.sh do not list hosts. These come from the scripts and config files build.sh calls.

Directly in build.sh:

- `npm install ... "esbuild@$_esbuild_version"` (build.sh:99), only when the esbuild module under `build/esbuild-node` is missing or has a different version. Registry host: not stated (npm default).

Through `retrieve_and_unpack_resource.py` (build.sh:58 or 60, and 90):

- Default (clone) mode, build.sh:58, via `ungoogled-chromium/utils/clone.py`:
  - `https://chromium.googlesource.com/chromium/src` (Chromium source at the tag, `--depth=2`; clone.py:81)
  - `https://chromium.googlesource.com/chromium/tools/depot_tools` (clone.py:102)
  - `https://github.com/GoogleCloudPlatform/gsutil` (clone.py:125)
  - `https://gn.googlesource.com/gn` (clone.py:153)
  - `gclient sync` with `--no-history --nohooks` (clone.py:167): the hosts of the dependencies named in Chromium's `DEPS` are not stated in these files.
  - PGO profiles with `--gs-url-base=chromium-optimization-profiles/pgo_profiles` (clone.py:178), a Google Cloud Storage bucket; the host name is not written out.
- Archive mode (`./build.sh -d`, build.sh:60): `https://commondatastorage.googleapis.com/chromium-browser-official/chromium-<version>-lite.tar.xz` plus its `.hashes` file (`ungoogled-chromium/downloads.ini:4-6`).
- Platform resources (build.sh:90), from `downloads-arm64.ini`:
  - clang/LLVM 23.1.0: `https://github.com/iXORTech/llvm-macos-buildbot/releases/download/...` (line 6; a third-party GitHub repo, not Google or LLVM)
  - Node 24.12.0: `https://nodejs.org/dist/...` (line 14)
  - Rust nightly 2026-09-08 and rustc-dev: `https://static.rust-lang.org/dist/...` (lines 22, 31)
  - Crubit sources: `https://github.com/google/crubit/archive/<revision>.tar.gz` (line 39)
  - `downloads-arm64-rustlib.ini` (`static.rust-lang.org`) is used only when the target differs from the host.
- `build_crubit.sh` (build.sh:106) runs `cargo build --release --locked`, which fetches Rust crates. Crate registry host: not stated in these files.

## (f) Resume or always start clean

Mostly starts clean. Facts:

- build.sh:54 runs `rm -rf "$_src_dir/out"` on every run, so the compile output is always thrown away and ninja never resumes from a previous `out/Default` through build.sh.
- README.md:156-159 says that after a failure you must remove `build/downloads_cache` (failure while downloading source) or `build/src` (failure during preparation or compilation) before re-running.
- Only two resume paths are documented or visible: `./build.sh -d` reuses downloaded source archives (build.sh:32), and README.md:140-151 says that if compilation finished but signing, notarization or dmg creation failed, run `./sign_and_package_app.sh` (or `MACOS_AD_HOC_SIGNING=1 ./sign_and_package_app.sh`) from the repo root without rebuilding.
- Inference, not tested: `retrieve_and_unpack_resource.py` saves a stamp of the source tree after cloning and only reuses `build/src` when the tree still matches it (functions `_source_clone_is_reusable` and `_write_clone_state`). Patching changes the tree, so a second run after patching should re-fetch and reset the source rather than continue.
- Not stated: whether running `ninja -C out/Default chrome chromedriver` by hand in `build/src` after a failed compile is supported. It is possible in principle, but build.sh would delete `out` on the next run.

## (g) `flags.macos.gn`: codecs

```
flags.macos.gn:9:  ffmpeg_branding="Chrome"
flags.macos.gn:13: proprietary_codecs=true
```

So the macOS build enables proprietary codecs with Chrome branding for ffmpeg. This feeds the open codec question in `docs/phase0/licences.md`. build.sh:71 builds `args.gn` by concatenating `ungoogled-chromium/flags.gn` and then `flags.macos.gn`, so the later file wins on a repeated key. `ungoogled-chromium/flags.gn` does not set either codec flag; it does set `chrome_pgo_phase=0`, which `flags.macos.gn:2` overrides with `chrome_pgo_phase=2`.

## Things the README does not say (found in the scripts)

- `go` must be on PATH: `retrieve_and_unpack_resource.py:415-417` raises "The Go executable is required but was not found in PATH". The README never names it. `scripts/check-prereqs.sh` checks it as an extra.
- `build.sh:95` calls `/opt/homebrew/bin/esbuild` by absolute path. An esbuild elsewhere on PATH is not used.
- `build.sh:8` and `sign_and_package_app.sh:5` call `greadlink` (from `coreutils`) before anything else.
- Python: see the section "Python version" below.
- Hosts: the clone path pulls from googlesource.com and Google storage, not only GitHub.

## What `scripts/check-prereqs.sh` checks, and what it does not

Checks: `xcodebuild -version`; at least 100 GB free on the repo volume; `python3` from PATH is between 3.9 and 3.13 (see "Python version"); PySocks and httplib2 import under that same `python3`; and these binaries: `brew`, `ninja`, `greadlink`, `node`, `npm`, `tsc`, `/opt/homebrew/bin/esbuild`, `go`. `python3.13` is no longer tested as a binary, because the build never calls it by name.

Not checked (no binary to test): `readline`, the Metal toolchain, `brew unlink binutils`, Perl, and that the Xcode app has been opened and its licence accepted.

## Python version

Which interpreter the build calls: plain `python3` from PATH. It is not pinned to `python3.13` anywhere in the files I read.

```
build.sh:66:  python3 "$_main_repo/utils/prune_binaries.py" "$_src_dir" "$_main_repo/pruning.list"
build.sh:67:  python3 "$_main_repo/utils/patches.py" apply "$_src_dir" "$_main_repo/patches" "$_root_dir/patches"
build.sh:69:  python3 "$_main_repo/utils/domain_substitution.py" apply -r ... -f ... "$_src_dir"
retrieve_and_unpack_resource.py:1:   #!/usr/bin/env python3
retrieve_and_unpack_resource.py:199: _run(sys.executable, utils / "clone.py", "-p", pgo_profile, "-o", SRC_DIR)
ungoogled-chromium/utils/clone.py:1: #!/usr/bin/env python3
ungoogled-chromium/utils/clone.py:176,183,192,...: run([sys.executable, ...])   (PGO, DAWN_VERSION, LASTCHANGE, gn gen.py)
sign_and_package_app.sh:149-150: python3 -c '...'   (notarization only; skipped when ad-hoc signing)
```

build.sh calls the retrieve script directly (build.sh:58, 60, 90), so the shebang picks `python3` from PATH; that process's `sys.executable` is then used for `clone.py` and the helper scripts clone.py starts. The prune, patch and domain-substitution utilities have the same shebang. The depot_tools `gclient` wrapper that clone.py runs (clone.py:167) is not in these files, so which interpreter it picks is not stated; clone.py sets `VPYTHON_BYPASS` (clone.py:66) so it uses the system Python.

What the README says, verbatim (README.md:75): "Install Python 3 via Homebrew: `brew install python@3.13` (Python 3.13 or earlier required for the depot_tools)". The files state no lower bound; 3.9 is my floor, not from the files. Allowed range used by the check: 3.9 to 3.13.

This machine: `python3` is `/opt/homebrew/bin/python3` = 3.14.7, so it is out of range. `python3.13` (3.13.15) is also installed, and `/opt/homebrew/opt/python@3.13/libexec/bin/python3` resolves to it. Putting that directory first on PATH is a way to make plain `python3` resolve to 3.13 (I ran only `python3 -V` there; I installed nothing). pip3 on that PATH is 3.13's pip, which is the one README step 2 needs. The check script reports PySocks/httplib2 only once `python3` is in range, so the module test and the version test always use the same interpreter.

## Build record (2026-11-27 to 2026-11-28)

Machine: Apple Silicon, 18 cores (6 performance, 12 efficiency), 48 GB RAM, macOS 27.2.1, Xcode 27.2 (27B52).

### What it took

| Attempt | Command | Result |
|---|---|---|
| 1 | `MACOS_AD_HOC_SIGNING=1 ./build.sh arm64` | Failed after 10 min 39 s at `tools/rust/build_bindgen.py`. |
| 2 | same, plus `-s /Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk` | Passed bindgen, crubit and `gn gen`. Compiled 8,560 of 57,794 steps, then the Mac panicked at 23:58. |
| 3 to 5 | `ninja -j N -C out/Default chrome chromedriver` in `build/src` (N = 8, then 12, then 16) | Resumed from the existing `out/Default`. Finished 02:15 with exit code 0 and no failed steps. |

Times: preparation (clone, prune, patch, domain substitution, toolchains) about 10 minutes. Compiling about 2 hours 35 minutes of wall-clock time in total (about 20 minutes at 20 jobs before the panic, the rest mostly at 16 jobs).

Disk: `third_party/ungoogled-chromium-macos/build` is 39 GB after the build. The app is 373 MB; the disk image is 145 MB.

### Problems found, with cause and fix

1. **Xcode 27.2's SDK cannot be used.** Chromium 157's bundled linker (`ld64.lld`) fails to read the SDK's `.tbd` files ("unknown target"; the SDK lists `arm64e.x1-macos`), so system libraries are not linked. Fix: pass `-s` with the macOS 26.5 SDK from the Command Line Tools (documented at README.md:119-127). Chromium's official SDK for this version is 27.0, which is not installed here.
2. **Default parallelism exhausts memory.** `build.sh` runs `ninja` with no `-j`, which is 20 jobs on this machine. With other apps open this used all 48 GB: the panic report shows about 14 MB free, about 32 GB compressed and 19 swap files ("watchdog timeout: no checkins from watchdogd in 94 seconds"). Fix: always pass `-j`. At 16 jobs with other apps closed, free memory never went below 81% and the CPU was fully used, so more jobs would not be faster.
3. **`build.sh` cannot resume** (it deletes `out/` at line 54). Resuming means running `ninja` directly in `build/src`, with `PATH` set to the Python 3.13 environment and `SDKROOT` set to the chosen SDK.
4. **The ad-hoc signed app does not start.** `sign_and_package_app.sh` signs with the hardened runtime and library validation. With an ad-hoc signature there is no team ID, and macOS refuses to load the framework ("mapping process and mapped file (non-platform) have different Team IDs"). Fix for local builds: `codesign --force --deep --sign - <app>` (plain ad-hoc signature, no hardened runtime). A distributable build needs a real Developer ID.
5. **First start can hang on a keychain prompt.** Chromium asks macOS for a "Safe Storage" keychain item. Automated launches must pass `--use-mock-keychain`.
6. **`sign_and_package_app.sh` hard-codes "Chromium Helper"** names, so it will not work once the product is renamed.

### Checks on the built app

- `Chromium --version` prints `Chromium 157.0.8103.78`.
- Headless load of `https://example.com` with a fresh profile returns the page (title "Example Domain").
- Windowed start with a fresh profile: 8 processes, 769 MB resident in total after 12 seconds with one tab.

### A memory guard for builds

During attempts 3 to 5 a small watcher sampled `memory_pressure` every second and was set to stop `ninja` if free memory fell below 20%, or fell 12 points within 5 seconds while under 50%. It never triggered. The build script should include this.

## BrowserLT build (2026-11-28 02:39 to 02:44)

`JOBS=16 scripts/build-macos.sh` on the tree left by the upstream build, with the five patches in `patches/series` in place.

- Incremental compile: 1,445 steps in 5 minutes 19 seconds, exit code 0, no failed steps.
- Branding file: `chrome/app/theme/chromium/BRANDING`. The app, framework and helper names all derive from it; no build file needed a patch.
- Output: `out/Default/BrowserLT.app` (the old `out/Default/Chromium.app` stays behind and is stale), copied to `build/BrowserLT.app`.

Checked on the running app with a fresh profile (driven through the built `chromedriver`, reading `chrome.settingsPrivate` on a settings page):

| Check | Result |
|---|---|
| `BrowserLT --version` | `BrowserLT 157.0.8103.78` |
| `CFBundleIdentifier` | `io.github.eltycodespace.BrowserLT` |
| `CrProductDirName` in Info.plist | `BrowserLT` |
| Helper apps | all named `BrowserLT Helper...` |
| Settings help page title | "Settings – About BrowserLT" |
| `vertical_tabs.enabled` | `true` (default) |
| `performance_tuning.high_efficiency_mode.state` / `.aggressiveness` | `2` / `2` |
| `browser.theme.user_color2` | `-13996069` (#2A6FDB), default |

Not checked at runtime: that a background tab is really discarded after about 15 minutes; how the sidebar looks; the profile path on a launch without `--user-data-dir`.

Notes for automated checks: headless `--dump-dom` cannot load `chrome://` pages, and `chrome://local-state` is disabled in this build. Screen capture and System Events prompts block when nobody is at the Mac.

### What the patch review found

- Memory Saver discards an ordinary idle background tab after about 15 minutes of awake time. Many tabs are protected and never discarded: the active tab of each window, pinned tabs, tabs playing audio, tabs with form edits, tabs with notification permission, tabs whose title or icon changes in the background (mail, chat), and tabs revisited more than 15 times.
- The Memory Saver setting is browser-wide, not per profile.
- Two of the five renamed strings (`IDS_ABOUT`, `IDS_SETTINGS_ABOUT_PROGRAM`) fall back to English in every language. About 700 other messages still say "Chromium".
- "Reset to default" theme now returns to the blue accent. The "Default" option in Customize still gives the Chromium baseline.
- Initial preferences are still read from a "Chromium" directory (`initial_prefs.mm:31`).

## Interface strings (2026-11-28)

Patch 0001 now changes only `BRANDING`. All interface strings are renamed by
`scripts/rebrand_strings.py`, which `scripts/build-macos.sh` runs after the
patch series. It rewrites `chrome/app/chromium_strings.grd` (with its `.grdp`
parts), `components/components_chromium_strings.grd` and their `.xtb`
translations.

Why a script and not a patch: grit keys each translation by a hash of the
English text. Changing the English changes the ID, and the translation is no
longer found. The five strings the first 0001 changed showed English in every
language ("Instellingen: About BrowserLT" in Dutch). The script computes each
message's ID before and after the rename with grit itself and moves the
translations to the new IDs.

Result on the tree: 694 messages renamed, 46,494 translations moved; a second
run prints `changed=0`. Checked in the running app, About page title:

| Language | Upstream | First 0001 | Now |
|---|---|---|---|
| en | Settings – About Chromium | Settings – About BrowserLT | Settings – About BrowserLT |
| nl | Instellingen: Over Chromium | Instellingen: About BrowserLT | Instellingen: Over BrowserLT |
| de | Einstellungen – Über Chromium | Einstellungen – About BrowserLT | Einstellungen – Über BrowserLT |

The language was set with `defaults write <bundle id> AppleLanguages '(nl)'`
and removed afterwards; `--lang` and `-AppleLanguages` on the command line
have no effect here.

Left as "Chromium", on purpose:

- "The Chromium Authors" (2 messages) and the link text in "made possible by
  the Chromium open source project" (2), in every language.
- "ChromiumOS" (18 messages, ChromeOS-only).
- Two `<ex>` examples for translators in `settings_strings.grdp` and
  `generated_resources.grd`; examples are never shown.
- Hindi and Nepali write the name in Devanagari; those are untouched.

"Chromium iOS" became "BrowserLT iOS" in two iOS-only strings.

### Renamed to "LT Browser" / "LT" (2026-11-28)

At the project owner's request the app is "LT Browser" (app, helpers,
framework, Dock and Finder) and the menu bar and interface text say "LT".
`rebrand_strings.py` reads `PRODUCT_SHORTNAME` from `BRANDING` and also
renames the earlier "BrowserLT", so the existing tree switched over in one
run (694 messages). Checked in the running app: About page "Settings – About
LT", Dutch "Instellingen: Over LT"; blocking proof and a 120 s phone-home run
pass. The bundle id (`io.github.eltycodespace.BrowserLT`), profile folder
(`~/Library/Application Support/BrowserLT`) and keychain item keep the
project name, so an existing profile keeps working. The build output is now
`build/LT Browser.app` (and `build/LT Browser-test.app` for tests).
