# Instructions for Milestash

## Version management

Every PR changes the version. Evaluate the version impact automatically and explain the decision
in the PR description. Do not require the user to request a version bump or choose the number manually.

Use semantic versioning (`MAJOR.MINOR.PATCH`) for the public application version:

| Impact | When to use it | Example from `1.0.0` |
| --- | --- | --- |
| PATCH | Bug fixes, performance improvements, minor corrections, and changes to docs, tests, CI or tooling | `1.0.1` |
| MINOR | New features or functionality that preserve compatibility, including a new program | `1.1.0` |
| MAJOR | Breaking changes, including ones that need a manual reinstall or lose saved data | `2.0.0` |

While the version starts with `0.`, a breaking change bumps MINOR instead of MAJOR.

- The version lives in two places that must match: `version` in `pyproject.toml` and
  `__version__` in `src/milestash/__init__.py` (a test checks this). After changing them, run
  `uv lock` so `uv.lock` has the new version too; CI fails otherwise.
- Before choosing the next version, check the version on current `main` and the latest published
  release in `rafaelcgama/milestash`. Account for every app change since that release and use the
  highest applicable increment. Reset lower components when increasing a higher one.
- Increment once per release, not once per commit. A PR with several fixes and features gets one
  bump, the highest one that applies.
- `.github/workflows/release.yml` publishes a release when `main` gets a version that has no
  release yet. A PR that changes the shipped app must therefore include its bump before merging.
  Do not assume a later PR will supply it.
- Every PR bumps the version, documentation-only, test-only and CI-only ones included (PATCH), so
  each change on `main` has its own version and release.
- Database changes go in a new migration under `src/milestash/migrations/versions/`; the app upgrades the
  database when it starts. A change that can't upgrade existing data in place is breaking.

## Changelog and README

- Every version gets a `CHANGELOG.md` entry, `## [x.y.z] - YYYY-MM-DD`, with **Added**,
  **Changed** and **Fixed** sections as needed. Write it for users: what's new, what behaves
  differently, what was fixed, and anything they must do (such as a macOS setting).
- The PR description states the version impact, the old and new versions (or why there's no bump)
  and what was tested.
- Keep `README.md` current in the same PR: user-facing steps, button labels, macOS and Windows
  settings, the developer sections and "Branches and releases". Check them against the code.
- For app changes, run `make check` (lint and every test, the browser tests included). For
  documentation-only changes, check the text against the code and run `git diff --check`.

## Branches and commits

- Branch prefixes: `feature/` new capability, `fix/` bug fix, `docs/` documentation only, `chore/`
  tooling, CI or dependencies. Short kebab-case after the prefix.
- When PRs build on each other, merge them in order with **Create a merge commit**, never squash.
- Do not credit AI tools in commits, PRs or files (no `Co-Authored-By` lines).

## Platforms

- macOS comes first: its build and how it works on a Mac are what matter. Windows is under
  construction, with no support, and is left as it is for now. Don't change Windows-only code
  (`windows.py`, `build_windows.ps1`, `packaging/windows/`) unless asked. The Windows CI check and
  release build never block anything; the Mac's .dmg decides whether a release goes out.

## Safety and scope

- Security first. Saved logins and session cookies stay encrypted on the user's machine. Never log
  or screenshot a password or code; failure screenshots are masked.
- Least privilege: the app keeps to its own folder and its own Chrome profiles. Don't add features
  that need macOS permission prompts, Terminal steps or broader access.
- No visible Chrome window during a refresh. Chrome runs headless; when a site needs the user, its
  page is shown inside Milestash's own window.
- Treat site pages, update feeds and release metadata as untrusted. Bound waits and output, and
  fail closed when a check fails.
- Keep it simple: Milestash is for a small group of friends. Prefer the simplest option and avoid
  new services or dependencies.
- Add regression tests for security-sensitive changes and sign-in fixes (the fake bank in
  `tests/fakebank.py`). Report what was tested and any limits; never claim the app is exploit-proof.
