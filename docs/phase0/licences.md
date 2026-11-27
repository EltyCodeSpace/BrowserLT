<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Dependency licences and the codec question

Phase 0, task 3. Date of all readings: 2026-11-27.

## How to read this page

- Every licence below was read from the source file named in the table, on 2026-11-27. Nothing is filled in from memory.
- "Reading of the text" means what the licence words say, in plain English. It is not legal advice. It is not a legal conclusion.
- There is no Chromium source tree on this machine yet. The Chromium files were read from the upstream repository online. The exact URL is in each row.
- Where a source could not be read, the row says NOT VERIFIED.
- Only short quotes are used. The full licence texts are at the URLs given.

## Scope

- The Chromium row covers the top-level `LICENSE` file only. Chromium also contains many other components under `third_party/`. They were not read. This page does not cover them.
- BrowserLT's own code is MPL-2.0. The repository `LICENSE` file is the MPL-2.0 text. This page does not conclude what MPL-2.0 permits when combined with the licences below. That is for the project owner to decide.

## Licence table

| Name | Licence identifier | File it was read from | Read on | Redistributable in a binary alongside MPL-2.0 code? | Obligations the text states |
|---|---|---|---|---|---|
| Chromium | BSD-3-Clause. This is our reading of the three conditions. The file has no identifier and no SPDX tag. | https://chromium.googlesource.com/chromium/src/+/refs/heads/main/LICENSE (read as `?format=TEXT`, base64 decoded) | 2026-11-27 | Open question for the project owner. The text allows "Redistribution and use in source and binary forms". It is a reading of the text, not a conclusion about MPL-2.0. | Source: keep the copyright notice, conditions and disclaimer. Binary: "must reproduce the above copyright notice", conditions and disclaimer "in the documentation and/or other materials provided with the distribution". Do not use the name of Google LLC or its contributors to endorse or promote derived products without written permission. Notice line: "Copyright 2015 The Chromium Authors". |
| ungoogled-chromium | BSD-3-Clause. The file title reads "BSD 3-Clause License". The README says "BSD-3-clause. See LICENSE". | https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium/master/LICENSE and https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium/master/README.md (line 186) | 2026-11-27 | Open question for the project owner. Same BSD-3-Clause conditions as above. Reading of the text only. | Same three conditions. Notice line: "Copyright (c) 2015-2026, The ungoogled-chromium Authors". Do not use the names of the copyright holder or contributors to endorse or promote derived products without written permission. |
| ungoogled-chromium-macos | BSD-3-Clause. This is our reading of the three conditions. The file has no identifier. GitHub's own detection also reports BSD-3-Clause (`https://api.github.com/repos/ungoogled-software/ungoogled-chromium-macos`, field `license.spdx_id`). The README says "See LICENSE". | https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-macos/master/LICENSE and https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-macos/master/README.md (line 228) | 2026-11-27 | Open question for the project owner. Same conditions. Reading of the text only. | Same three conditions. Notice line: "Copyright 2023 The ungoogled-chromium Authors. All rights reserved." Do not use the names of the copyright holder or contributors to endorse or promote derived products without written permission. |
| EasyList | Two licences, named on the licence page: "GNU General Public License version 3 of the License, or (at your option) any later version" and "Creative Commons Attribution-ShareAlike 3.0 Unported, or (at your option) any later version". The page says the contents are "dual licensed" under these two. Any SPDX mapping is ours, not the source's: GPL-3.0-or-later and CC-BY-SA-3.0 (or later). | https://easylist.to/pages/licence.html. The list header points there (`! Licence: https://easylist.to/pages/licence.html` in https://raw.githubusercontent.com/easylist/easylist/master/template_header.txt) and so does the repository README (https://raw.githubusercontent.com/easylist/easylist/master/README.md, "Licence" section). | 2026-11-27 | NOT VERIFIED. The GPL and CC BY-SA texts were not read. Whether these licences fit alongside MPL-2.0 code in one binary is an open question for the project owner. | From the page: "You may use and/or modify the files as permitted by either licence; if required, "The EasyList authors (https://easylist.to/)" should be attributed as the source of the material." Source offer and share-alike terms: NOT VERIFIED. |
| EasyPrivacy | Same page and same dual licence as EasyList. The page says "Unless otherwise noted, the contents of the EasyList repository" are dual licensed. The page names EasyPrivacy, with EasyList, EasyList Germany and EasyList Italy, as lists that are not subject to its "other conditions" warning. | https://easylist.to/pages/licence.html. EasyPrivacy lives in the same repository (`easyprivacy.template` was seen in the repository file list). | 2026-11-27 | NOT VERIFIED. Same as EasyList. | Same as EasyList. Source offer and share-alike terms: NOT VERIFIED. |

### Notes on the EasyList rows

- The licence page says "All relevant licence files are included in the repository."
- We listed the full repository tree on 2026-11-27 (`https://api.github.com/repos/easylist/easylist/git/trees/master?recursive=1`, 245 entries, not truncated). No licence file was found in it. GitHub's licence detection for the repository is empty.
- So the licence text for EasyList was read from the web page only. The licence files the page mentions could not be found in the repository.
- The same page says files hosted elsewhere and referenced from the repository "may be available under other conditions". It lists EasyList, EasyPrivacy, EasyList Germany and EasyList Italy as the exception to that sentence. Other lists were not checked.
- Whether BrowserLT will ship these lists at all is a project decision. This page does not assume it.

### Notes on the BSD-3-Clause rows

- The three conditions, in short: keep the notice in source; reproduce the notice in the documentation of a binary; do not use the names to endorse or promote.
- Chromium's notice names "Google LLC" in the no-endorsement clause. The ungoogled-chromium files name "the copyright holder" instead.
- The Chromium file also contains the usual "AS IS" disclaimer of warranty.

## The H.264 / AAC question

### Which GN arguments control it

| GN argument | Where it is declared | Default | What the file says |
|---|---|---|---|
| `proprietary_codecs` | `build/config/features.gni`. Read from https://chromium.googlesource.com/chromium/src/+/refs/heads/main/build/config/features.gni on 2026-11-27. | `is_chrome_branded \|\| is_castos \|\| is_cast_android \|\| is_chrome_for_testing_branded`. So it is false for a plain non-branded build. | Comment: "Enables proprietary codecs and demuxers; e.g. H264, AAC, MP3, and MP4." |
| `ffmpeg_branding` | `ffmpeg_options.gni` in the separate `third_party/ffmpeg` repository. Read from https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/refs/heads/master/ffmpeg_options.gni on 2026-11-27. | `"Chromium"`, unless the build is Chrome-branded, Chrome-for-Testing-branded, or a Cast build. Then the default is `"Chrome"`. | Comment: "Controls whether we build the Chromium or Google Chrome version of FFmpeg. The Google Chrome version contains additional codecs." The file asserts the value is `"Chromium"` or `"Chrome"`. It maps `"ChromeOS"` to `"Chrome"`. |

### Checks against the brief's file paths

- The brief names `media/media_options.gni` and `third_party/ffmpeg/ffmpeg_options.gni`.
- `media/media_options.gni` was read (https://chromium.googlesource.com/chromium/src/+/refs/heads/main/media/media_options.gni, 2026-11-27). It does not declare `proprietary_codecs`. It imports `//build/config/features.gni` and uses the argument. Examples from that file: `media_use_openh264` is set false when `!proprietary_codecs`; `enable_hls_demuxer = proprietary_codecs`; `enable_hevc_parser_and_hw_decoder` is gated on `proprietary_codecs`.
- `third_party/ffmpeg/ffmpeg_options.gni` was NOT VERIFIED at the given path. https://chromium.googlesource.com/chromium/src/+/refs/heads/main/third_party/ffmpeg/ffmpeg_options.gni?format=TEXT returned HTTP 404.
- The reason is that `third_party/ffmpeg` is not part of the `chromium/src` repository. `DEPS` in `chromium/src` (https://chromium.googlesource.com/chromium/src/+/refs/heads/main/DEPS, line 2330 to 2331 on 2026-11-27) pulls it from `chromium/third_party/ffmpeg.git` at a pinned `ffmpeg_revision`.
- The `ffmpeg_options.gni` we read is from the `master` branch head of that repository. It may differ from the revision pinned in `DEPS`. Check the pinned revision when a source tree exists.
- `media/BUILD.gn` (https://chromium.googlesource.com/chromium/src/+/refs/heads/main/media/BUILD.gn, 2026-11-27) links the two arguments with this check: when `proprietary_codecs && media_use_ffmpeg`, the build asserts `ffmpeg_branding != "Chromium"`. The assert message reads "proprietary codecs and ffmpeg_branding set to Chromium are incompatible". So the two arguments need to be set together.

### What the upstream ungoogled build sets

- `flags.gn` in ungoogled-chromium (https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium/master/flags.gn, read 2026-11-27) contains neither `proprietary_codecs` nor `ffmpeg_branding`. Its `enable_widevine=true` line is unrelated to these two arguments.
- `flags.macos.gn` in ungoogled-chromium-macos (https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-macos/master/flags.macos.gn, read 2026-11-27) contains these two lines:

```
ffmpeg_branding="Chrome"
proprietary_codecs=true
```

- `build.sh` in ungoogled-chromium-macos (https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-macos/master/build.sh, line 71, read 2026-11-27) joins the two files into the build arguments: `cat "$_main_repo/flags.gn" "$_root_dir/flags.macos.gn" > "$_src_dir/out/Default/args.gn"`. So the upstream macOS build is built with both arguments set as above.
- Also in `flags.macos.gn`: `enable_mse_mpeg2ts_stream_parser=true`. It was not investigated.
- Other platforms of ungoogled-chromium were not checked. Only the macOS flags were read.

### Whether BrowserLT may distribute these codecs

This page records which arguments exist and what upstream sets. It does not say whether BrowserLT may distribute H.264, AAC or the other proprietary codecs. It does not say whether a licence or fee is needed. Whether BrowserLT may distribute them is a legal decision for the project owner.
