# Contributing to BrowserLT

The project is at the design stage. The most useful contributions right now
are comments on the design document and on the Phase 0 issues.

## Ground rules

- **Privacy is a release gate.** A change that makes the browser contact any
  server without the user asking will not be merged. This includes telemetry,
  crash reporting, remote configuration and third-party list hosts.
- **Memory is a release gate.** A change that adds a long-lived process or a
  web-page-based piece of interface needs a measurement and a reason.
- **Keep patches shallow.** New behaviour goes in our own files. A patch to a
  Chromium file should only add a hook that calls into them, so upstream
  updates stay cheap.
- **One change per pull request**, with the reason in the description.

## Workflow

1. Open or pick an issue and say you are taking it.
2. Branch from `main`; do not push to `main` directly.
3. Open a pull request that links the issue and says how you tested it.

## Licence

By contributing you agree that your contribution is licensed under the
Mozilla Public License 2.0.
