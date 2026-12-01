# Verification report — v0.1.0

Date: 2026-12-01. Statuses below are measured results, not intentions. Anything not executed is marked NOT RUN or NOT COVERED.

## Environments

| Where | Details |
|---|---|
| Workstation | Linux 6.12 (Debian 13), KDE Plasma on native Wayland, Python 3.13.5, uv 0.13.10 |
| Target stack | pywebview 6.2.1, PySide6 6.12.0 (Qt 6.12.0, Chromium 140.0.7339.225) |
| Server stack | mcp 2.3.0, websockets 16.1.1, watchfiles 1.3.0 (see `uv.lock`) |
| GitHub Actions | ubuntu-latest; core job on Python 3.11, 3.12, 3.13, 3.14; GUI job on Python 3.12 under Xvfb with `QT_QPA_PLATFORM=xcb` |

## What was run

| Check | Result |
|---|---|
| `uv run pytest -m 'not gui'` (unit, synthetic CDP fixture, real MCP v2 stdio discovery) | 20 passed (workstation and CI, Python 3.11–3.14) |
| `uv run pytest -m gui` (real Qt windows, real Python bridge, through MCP stdio) | 3 passed on KDE Wayland; 3 passed in CI under Xvfb |
| `scripts/legacy_client.py` with `mcp>=1,<2` (SDK v1 client) | passed (workstation and CI): lists 21 tools, calls `get_guide` |
| `uv build`, then `uvx --from dist/*.whl` outside the repository: `--version`, `doctor`, `skills list`, `skills export` (second export refused) | passed |
| Full agent scenario through `uvx --from git+https://github.com/bigbatmanorg/pywebview-driver-mcp@<ref>` | 31 of 31 checks passed (see below) |

### Published-package scenario

The MCP client started the server with `uvx` from the public GitHub repository, from working directory `/`. The application was a copy of `examples/vanilla` in a separate uv project with its own `pywebview[pyside6]` environment, launched with `["uv","run","python","main.py"]`. Checks, all through MCP tool calls only:

- Discovery: 21 tools, server instructions, 13 guide and skill resources, 2 prompts, `get_guide` served from the installed package.
- Launch, accessibility-based snapshot, fill with Unicode, checkbox, select, click by ref, Enter by keyboard.
- Python bridge side effect verified independently by reading the counter file in the isolated profile directory.
- Disabled, ambiguous and modal-covered targets rejected with `DISABLED`, `AMBIGUOUS_LOCATOR`, `OCCLUDED`.
- Console error, uncaught exception, HTTP 404 and application stdout retrieved from diagnostics.
- Screenshot returned as MCP image content; the image was inspected and matched the expected UI.
- Editing `index.html` and `style.css` on disk triggered one page reload (same PID); the old ref returned `STALE_REF`.
- Editing `main.py` triggered one restart: same session, new PID and generation, new backend behaviour, persisted counter intact.
- `stop` left no application processes.

## Defects found and fixed during verification

| Defect | Fix | Regression test |
|---|---|---|
| Server could not start: it imported a Skills adapter that mcp 2.3.0 does not contain | Skills are served as `skill://` resources and through `get_guide`; no extension methods are invented | `tests/test_protocol.py` |
| Protocol test used client APIs that do not exist | Rewritten against the real client | `tests/test_protocol.py` |
| `press` with a locator clicked the element first: buttons fired twice and the caret moved into the middle of text | Focus without clicking; actionability is still checked | `test_input_recovery_and_cleanup` |
| `interact type` with a locator clicked the element and could place the caret mid-text | Same focus path | `test_input_recovery_and_cleanup` |
| Blank stderr lines were recorded; HTTP and watcher logs were written to the server's stderr | Filtered and silenced | `test_input_recovery_and_cleanup` (blank lines) |
| Development and testing guides were duplicate copies of the skill files | `get_guide` reads the skill files | `test_guides` |
| CI GUI job lacked Qt's X11 libraries | Package list completed | CI run |

## Acceptance accounting

| ID | Status | Evidence |
|---|---|---|
| A01 | PASS | Build, wheel install outside repo, stdio discovery of tools, resources and prompts |
| A02 | PARTIAL | SDK v1 and v2 clients list and call tools; `get_guide` works tool-only. Skills extension methods (`skills/list`, `skills/get`) NOT COVERED: the tested SDK has no adapter. Skill files are readable as `skill://` resources |
| A03 | PASS | Published-package scenario: external project environment, target found, bridge readiness, isolated profile, screenshot |
| A04 | PASS | Roles, names and states in snapshot; click, Unicode fill, key chords, select, checkbox, hover, scroll; bridge side effect read from disk |
| A05 | PASS | Duplicate, missing, disabled and covered elements fail without clicking; stale ref rejected after reload and restart |
| A06 | PARTIAL | Explicit selection among two real windows; ambiguity covered by unit test only, not with real windows |
| A07 | PARTIAL | Console, exception, network 404, stdout, stderr and exit status retrieved; cursor and bounds covered by unit tests. A failed connection (as opposed to an HTTP error status) was not exercised on real Qt |
| A08 | PASS | Frontend edit: one reload, same PID and profile, updated UI, bridge still working |
| A09 | PASS | Backend edit: one restart, same session, new PID and generation, new behaviour, persisted data, old refs fail |
| A10 | PARTIAL | Mixed edits restart once, pause/resume, exclusions: verified on the synthetic CDP fixture and unit tests, not on real Qt. Edits during an in-progress reload and reload-loop limiting NOT RUN |
| A11 | PARTIAL | Startup failure, kill -9 crash on real Qt, CDP timeout (unit): structured errors, diagnostics retained, explicit restart recovers. Target loss without process exit NOT RUN |
| A12 | PARTIAL | Attach to a real Qt endpoint, snapshot, restart refused, detach leaves the app running; non-loopback and mismatched WebSocket endpoints rejected in unit tests. Clicking through an attached session NOT RUN |
| A13 | PARTIAL | Independent sessions on the synthetic fixture; stdio EOF cleans up a real Qt process. Request cancellation NOT RUN |
| A14 | PASS (documentation) | Native dialogs, devices and desktop are documented and reported as not covered; no automation is attempted |
| A15 | PASS | Guides and skills served from the wheel and from the Git install; export refuses to overwrite; no Node.js involved |
| A16 | PASS | Published-package scenario above |
| A17 | PARTIAL | Reload off by default; temporary profile reported as `best_effort` and used by the fixture. `app_specific` profile mode not exercised with a real application |
| A18 | PARTIAL | Redaction, guide path traversal, malformed argv and locator, timeout, evidence cap, process cleanup, watch-root boundary: unit tests. Port allocation race NOT RUN |

## Not covered

- Skills extension protocol methods; BatCode integration; any renderer other than Qt WebEngine; Windows and macOS.
- Native dialogs, window decorations, full-desktop screenshots, audio and video devices.
- Iframes and shadow DOM are not traversed.
- X11 was exercised only under Xvfb in CI, not on a physical X11 desktop.

## Reproduce

```sh
uv sync --group gui
uv run pytest -m 'not gui'
uv run pytest -m gui            # or: xvfb-run -a env QT_QPA_PLATFORM=xcb uv run pytest -m gui
uv run --isolated --no-project --with 'mcp>=1,<2' python scripts/legacy_client.py "$PWD/.venv/bin/python"
uv build
uvx --from "$(ls dist/*.whl)" pywebview-driver-mcp skills list
```
