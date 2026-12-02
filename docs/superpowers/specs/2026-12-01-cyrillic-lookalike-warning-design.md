# Cyrillic lookalike warning — design

Status: draft for the owner's approval. Date: 2026-12-01.

## Intent

Raise LT Browser's security level against homograph phishing: an address
such as `аpple.com`, where the first letter is the Cyrillic "а", looks
identical to `apple.com`. Before such a site loads, LT stops and asks
whether the address is right. LT's interface (sidebar, command bar) shows
the address less prominently than a classic address bar, so a visible
warning matters more here than in Chrome.

## Goals

- Warn **before any request reaches the site** when a domain name uses
  Cyrillic letters that look Latin (owner's choice "B, alleen lookalikes").
- When the domain looks like a well-known one, suggest it:
  "Bedoelde je apple.com?".
- Adjustable in Settings (owner's choice "a plus b"):
  - a. how strict: lookalike letters (default), every Cyrillic letter, or
    never;
  - b. the list of sites where you chose "continue anyway", each with a
    remove button.
- "Continue anyway" is remembered per site and survives a restart.

## Non-goals

- Greek, Armenian and other scripts (owner left them out; easy to add
  later).
- The path or query of a URL (a Russian Wikipedia page is no risk).
- Reviving Chromium's own lookalike warning as a whole. It needs the
  Safety Tips config, which normally arrives through the component updater
  and is not present in LT (see Findings). Bundling it falls under the rule
  "no block lists bundled without OK" and is out of scope.

## Anti-goals

- Warnings on ordinary Russian, Bulgarian or Ukrainian sites such as
  `пример.рф`, `яндекс.рф` or `мехс.ru` in the default mode.
- Any DNS lookup or connection to the suspicious host before the user
  chooses.

## Findings that shape the design

1. **Chromium's lookalike warning never fires in LT today.**
   `LookalikeUrlService::CheckUrlForLookalikes` returns early when the
   Safety Tips config is missing (`if (!proto)`), and that config is only
   set by the Safety Tips component installer. The owner's profile has an
   empty `SafetyTips` folder. So the "Did you mean …?" page exists in the
   code but is dead.
2. **Upstream decides late.** `LookalikeUrlNavigationThrottle` runs its
   checks in `WillProcessResponse`, after the request went out. Our check
   must run in `WillStartRequest` and `WillRedirectRequest`.
3. **What still works:** the IDN spoof checker
   (`components/url_formatter/spoof_checks/idn_spoof_checker.cc`) shows
   suspicious domains as punycode (`xn--…`). It already has the rules we
   need: mixed-script detection, a list of Latin-looking Cyrillic letters
   (`[аысԁеԍһіюкјӏморԗԛѕтԝхуъьҽпгѵѡ]`) with Cyrillic TLD exceptions
   (`bg by kz pyc ru su ua uz` and Cyrillic IDN TLDs such as `рф`), and a
   top-domain match that yields the suggestion.

## Approaches considered

1. **Hook into Chromium's lookalike throttle and blocking page** — chosen.
   Reuses the existing full-page warning, its translated strings and its
   "go back / continue" handling. Cost: patches touch upstream files, so
   they need care at each Chromium update.
2. Own throttle and own warning page in LT code: independent of upstream,
   but much more new work (page, strings, memory per site). Not chosen.
3. A bar or popup after the page loaded: too late, the site already got
   data. Rejected.

## The rule

Only the host is checked, for `http` and `https` URLs, not for localhost or
non-unique (intranet) names. The host is checked in its Unicode form.

| Mode | Warn when |
|---|---|
| Lookalike letters (default) | the host contains at least one Cyrillic letter from the lookalike set above **and** the IDN spoof checker rejects it (result other than safe) **or** it matches a top domain |
| Every Cyrillic letter | the host contains at least one Cyrillic letter |
| Never | never |

Use `url_formatter::UnsafeIDNToUnicodeWithDetails` (or the spoof checker
directly) for the spoof result and `matching_top_domain`.

Expected outcomes in the default mode (from the spoof checker's own test
cases, to be pinned by our tests):

| Host | Warn? | Suggestion |
|---|---|---|
| `аpple.com` (Cyrillic а + Latin) | yes (mixed script) | apple.com |
| `аррӏе.com` (all lookalike Cyrillic) | yes (whole-script confusable) | apple.com |
| `ѕсоре.com` | yes | none, unless a top domain matches |
| `курс.com` | no (allowed word) | — |
| `пример.рф`, `яндекс.рф`, `мехс.рф` | no | — |
| `мехс.ru`, `ѕсоре.ru` | no (Cyrillic TLD exception); yes only if it matches a top domain | — |
| `apple.com` | no (no Cyrillic) | — |
| `яндекс-mail.com` (mixed; е and с are lookalikes) | yes | — |
| `яжл-mail.com` (mixed; no lookalike letters) | no | — |
| `gооgle.com` | yes | google.com (check it is not ungoogled's substituted name) |

Note: the lookalike-set pre-filter is my call, to keep to "B, alleen
lookalikes": a mixed label whose Cyrillic letters all look non-Latin does
not warn in the default mode.

Suggestions come only from Chromium's compiled-in top-domain list (about
8,400 global domains). A lookalike of a Dutch or Belgian bank still gets
the warning, but without "Bedoelde je …?". Adding names would be a bundled
list and needs the owner's OK; out of scope.

Known gap: a lookalike under `.ru` or `рф` of a site that is not a top
domain passes in the default mode. The strict mode covers it.

## Behaviour

- **Where:** in `LookalikeUrlNavigationThrottle`, a new LT check in
  `WillStartRequest` and in `WillRedirectRequest` (every hop of a redirect
  chain is checked before it is requested). It runs before, and
  independent of, upstream's early returns (`!proto`, `IsSafeTLD`,
  `IsTopDomain`, engaged sites). Visiting a site often never silences the
  warning; only "continue anyway" does, so the allowlist in Settings is
  the full truth.
- **Only main-frame navigations** (the throttle is already only added for
  the outermost main frame). Prerendered navigations are cancelled, as
  upstream does.
- **Page:** the existing `LookalikeUrlBlockingPage`.
  - With a suggestion: the "Bedoelde je apple.com?" variant.
  - Without one: the variant for a domain that failed spoof checks (no
    target site).
- **Go back:** as upstream.
- **Continue anyway:** adds the **full host** that was warned about to the
  allowlist pref, then loads the page. (My call: upstream keys by eTLD+1,
  but in a permanent list that would let one click on `аpple.example.com`
  silence every later Cyrillic subdomain of `example.com`.)
- **Redirects:** when a hop in a redirect chain is the lookalike, that
  hop's host is allowlisted and "continue" restarts the original navigation
  from its first URL, so earlier hops and their cookies replay; a POST body
  is not resent. (My call; may need a small subclass of the controller
  client with per-tab state.)
- **Wording:** the page reuses upstream's translated texts. If the Dutch
  text is formal (u) or the button says "Negeren", LT overrides those few
  strings with informal Dutch ("Toch doorgaan"). Settings strings are new
  anyway, so the rebuild cost is paid once.
- **Incognito:** the warning works; "continue anyway" holds for the
  incognito session only and is not written to disk.
- **Spaces:** the allowlist belongs to the profile and is shared by all
  Spaces (per-Space storage separates site data, not settings).

## Settings

- Prefs (profile, registered in `chrome/browser/browserlt/browserlt_prefs.cc`):
  - `browserlt.lookalike_warning.mode`: integer, 1 = lookalike letters
    (default), 2 = every Cyrillic letter, 0 = never.
  - `browserlt.lookalike_warning.allowed_sites`: list of strings (eTLD+1).
- UI: one block in Settings → Privacy and security, Dutch, informal:

```
Nagemaakte adressen
  Waarschuwen bij:  (•) Letters die op Latijnse lijken
                    ( ) Elke Cyrillische letter
                    ( ) Nooit
  Toegestane sites:  аpple.com   [Verwijderen]
                     (Nog geen sites.)   ← empty state
```

- Sites are shown in Unicode with the punycode form next to them, so the
  user sees what they allowed.
- No LT patch adds to the settings page yet. This is the first one, so it
  sets the pattern.

## Verification

- Unit tests for the rule function (pure function: host + mode → warn,
  suggestion), with the table above as cases. They go in the existing LT
  unit-test target.
- End-to-end (chromedriver, temporary profile, mock keychain):
  - the warning shows for `аpple.com` and `аррӏе.com`;
  - no warning for `пример.рф`;
  - "continue anyway" adds the site to the pref, and the next visit does
    not warn;
  - removing the site from the list makes it warn again;
  - mode "never" and mode "every Cyrillic letter" behave as specified;
  - a redirect from a normal site to a lookalike warns.
- Network test in the style of `tests/command_bar/no_network_macos.py`: the
  netlog shows no DNS lookup or connection to the lookalike host before the
  choice. This covers navigation from the command bar too, including any
  preconnect. The promise in the UI is worded to match what this test
  shows.

## Left to the builder

- Which existing `LookalikeUrlMatchType` drives each page variant, and
  whether the blocking page needs a small change to be shown from
  `WillStartRequest` (UKM source id, signed-exchange flag).
- How the settings block binds to the prefs (direct pref binding in the
  settings page vs a small handler), and in which patch the hunks live,
  following the patch rules in the test recipe.
- New strings for the settings block (Dutch and English), with the
  `.grdp`/gritdeps rule and its rebuild cost (~10 min at JOBS=16).

## Deviations in the build

Where the build differs from the text above:

- **Allowed-sites pref:** a dictionary, canonical ASCII host (punycode) to
  its Unicode form, not a list of eTLD+1 strings. Settings shows the Unicode
  form and cannot convert punycode in JavaScript.
- **Key:** the full host, lowercase, no trailing dot, with a leading `www.`
  stripped. Allowing `аpple.com` therefore also allows `www.аpple.com`.
- **Back/forward cache:** every main-frame document on a host with a
  Cyrillic letter is kept out of the cache, in every mode. A restore would
  skip the throttle, so a removed host or a stricter mode would not warn on
  Back. Cost: Back and Forward reload those pages.
- **Mode 2 wording:** a host that warns only in mode 2 gets a neutral page,
  "Dit adres gebruikt Cyrillische letters", not the lookalike texts.
- **Safe button without a suggestion:** it goes back in history (or to the
  new tab page, replacing the warning, when the tab cannot go back). The
  warning stays as the forward entry and warns again on Forward.
- **"Continue" restart:** it replays the first URL of the chain with that
  request's referrer and transition. A reload of the warning, or a form
  submission, restarts as a link (the replay is a GET).
- **Incognito:** allowances live in memory on the incognito profile, not in
  a pref overlay; mode and allowed sites are read live from the normal
  profile.
- **"Preload pages" (Settings > Performance, off by default in LT):** when
  it is on, Chromium preconnects, looks up and prefetches hosts ahead of a
  navigation, before any navigation throttle runs. The build keeps a host
  that would warn (same verdict: mode, then allowed sites) off those paths
  too: the preconnect layer refuses it for every caller (navigation start,
  address bar, links, the page's own hints), the navigation's own early
  preconnect skips it, speculation-rules and other
  prefetches find it ineligible, and a no-state prefetch of it is
  cancelled. `no_network_macos.py --preload` checks the promise with the
  setting on. Requests a page makes itself (fetch, images, iframes) stay out
  of scope.
- **Client-side redirects** (meta refresh, `location.replace` while the page
  loads): Chromium starts such a navigation's redirect chain at the page
  that redirects, so "continue" asks for that page again and the user
  reaches the lookalike only when it redirects a second time. A page that
  redirects only once leaves the user on it, with the lookalike host
  already allowed. `lookalike_macos.py` pins both.
