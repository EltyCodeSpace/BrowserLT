<!-- This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. -->

# Third-party notices

DRAFT. Phase 0. Not yet checked by the project owner.

BrowserLT's own code is MPL-2.0 (see `LICENSE`). BrowserLT builds on the projects below. The licence identifiers here were read from each project's own files on 2026-11-27. How they were read, and what is not verified, is in `docs/phase0/licences.md`. That file also has the open questions.

This list covers the top-level licence of each project only. It does not list the other components inside Chromium (`third_party/`). They have not been read yet.

| Project | Licence | Licence text | Notice line in that text |
|---|---|---|---|
| Chromium | BSD-3-Clause (our reading of the text; the file has no identifier) | https://chromium.googlesource.com/chromium/src/+/refs/heads/main/LICENSE | Copyright 2015 The Chromium Authors |
| ungoogled-chromium | BSD-3-Clause | https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium/master/LICENSE | Copyright (c) 2015-2026, The ungoogled-chromium Authors |
| ungoogled-chromium-macos | BSD-3-Clause (our reading of the text; the file has no identifier) | https://raw.githubusercontent.com/ungoogled-software/ungoogled-chromium-macos/master/LICENSE | Copyright 2023 The ungoogled-chromium Authors. All rights reserved. |
| EasyList (converted and shipped inside the app, downloaded again at each build) | Dual licence as stated on its licence page: GNU General Public License version 3 or later, or Creative Commons Attribution-ShareAlike 3.0 Unported or later. Not verified against the licence texts. | https://easylist.to/pages/licence.html | "The EasyList authors (https://easylist.to/)", if attribution is required |
| EasyPrivacy (converted and shipped inside the app, downloaded again at each build) | Same as EasyList | https://easylist.to/pages/licence.html | Same as EasyList |

What a binary release must contain is for the project owner to decide. The BSD-style texts above ask for their notice to be reproduced with binary distributions (see `docs/phase0/licences.md`, a reading of the text only).
