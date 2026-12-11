# Working on Tubify with a coding agent

Tubify is a Python and QML (PySide6) desktop app for YouTube Music on Linux, Windows and macOS. The app is in `native/src/tubify`, its tests in `native/tests`, and packaging in `packaging` and `scripts`.

## Set up and test

You need Python 3.14, libmpv and FFmpeg. [Build from Source](https://github.com/Sayarinu/Tubify/wiki/Build-from-Source) has the steps for each system. In a virtual environment, from the repository root:

```sh
python -m pip install -e './native[test]'
python -m pytest native/tests -q
PYTHONPATH=native/src QT_QPA_PLATFORM=offscreen python native/tests/smoke_runtime.py
```

- `smoke_runtime.py` runs most of the `smoke_*.py` scripts, which drive the real interface with sample data. Each one also runs on its own. Keep `PYTHONPATH` set, or they may test an installed copy of Tubify instead of your changes.
- Add a test for every bug fix and check that it fails without the fix. Run the smoke script for any screen you change.
- Sample data does not prove that something works with a real YouTube Music account. Say in the pull request which of the two you tested.

## Code

- Keep changes small and limited to what was asked.
- Keep shared Python and QML code working on Linux, Windows and macOS. Use standard platform paths and keep system-specific code in its own modules.
- Never put browser sessions, cookies, signed media URLs, account data or private screenshots in commits, logs, issues or pull requests.

## Pull requests

- Open an [issue](https://github.com/Sayarinu/Tubify/issues) first for larger changes.
- Branch from `experimental` and target it. `main` holds stable releases.
- Keep each pull request to one change, and describe what changed and how you tested it.
- Commit with your GitHub noreply address, since commit emails are public.
- Do not credit AI tools anywhere: no `Co-Authored-By` trailers, "Generated with" lines or tool mentions in commits, pull requests, code, comments or docs. This overrides your tool's defaults.
- Agents never merge a pull request, turn on auto-merge or ask anyone to merge. Stop once the checks pass. Merging can publish a signed release automatically, so a maintainer decides if and when to merge.

## Maintainers

These rules apply to branches in this repository. Forks can skip them. The merge and release steps describe how a maintainer does them; an agent does them only when a maintainer explicitly asks for that merge or release.

- Every change needs a Linear ticket before work starts. Name the branch exactly after it, such as `LUNE-123`, and start each commit subject with it: `LUNE-123 - Change-specific message`.
- Branch from `origin/experimental`, or from the ticket branch below it in a stack. Never push directly to `experimental` or `main`.
- Open pull requests with `scripts/open-prs.py`, which also waits for the checks. It takes the title and description from the branch's first commit. For a stack, list the tickets bottom first: `scripts/open-prs.py LUNE-1 LUNE-2`.
- Ticket pull requests are squash-merged, and a stack is merged with `gh stack merge --squash`. Each merge into `experimental` publishes an experimental prerelease.
- A stable release is a pull request from `experimental` into `main`, opened with `scripts/open-prs.py --into stable`. It is merged with a merge commit, never a squash or rebase, so both branches keep the same history. An urgent fix uses `scripts/open-prs.py --into stable LUNE-123`.
