# Verification report — development preview

## Executed here

- Python 3.13.5, Linux, existing `httpx`, `websockets`, `watchfiles`, `pydantic`, pytest.
- `pytest -q tests/test_core.py`: **19 passed**. Covers typed locator validation, loopback WebSocket validation, target ambiguity, watch classification/exclusion, redaction and evidence cap, packaged skill file export, environment filtering, real WebSocket CDP reply/event/timeout handling, process-group port ownership, startup error cleanup, and real process/watchfiles integration using the synthetic CDP fixture. The synthetic fixture verifies supervisor, not rendering or Qt behavior.
- `python -m compileall -q src examples`: passed.
- `node --check src/pywebview_driver_mcp/backends/snapshot.js`: passed (syntax check only; Node is NOT a package/runtime dependency).
- `PYTHONPATH=src python -m pywebview_driver_mcp skills list`: lists both packaged skills.

## Blockers

This environment cannot resolve `pypi.org` (DNS failure on package install). MCP SDK v2, Hatchling, PySide6 and PyWebView are not installed. No real Qt GUI or MCP wire tests could run. `uv lock --offline` also fails because registry dependencies are not cached; no lockfile has been fabricated. Run `uv lock` and commit `uv.lock` in the repository with normal package access. No built wheel or clean uvx install was verified. The GitHub repository is not created/published by this archive. SDK v2 and Skills registration follow published docs but are unexecuted here. This is not a certified v0.1 release.

## Acceptance accounting

| ID | Status | Evidence / remaining validation |
|---|---|---|
| A01 | NOT RUN | Build/wheel/stdio test requires SDK and registry |
| A02 | NOT RUN | Real v2 skills/stdio test and separate v1 client script included |
| A03 | NOT RUN | Real Qt launch, screenshot, external target environment |
| A04 | NOT RUN | Real Qt input/Unicode/select/bridge assertions |
| A05 | PARTIAL | Validation and identity logic implemented; real Qt actionability and stale refs in GUI test |
| A06 | PARTIAL | Target ambiguity unit test; real multiwindow test included |
| A07 | PARTIAL | Bounded redaction and WS events tested; real console/network test pending |
| A08 | PARTIAL | Real watcher + synthetic CDP page refresh with same PID passed; Qt reload pending |
| A09 | PARTIAL | Managed process restart with same session passed on synthetic CDP; actual Qt bridge/persistence pending |
| A10 | PARTIAL | Real watch pause/resume and mixed changes coalescing passed; real GUI busy/load stress pending |
| A11 | PARTIAL | Startup exit and CDP timeout tested; Qt crash scenarios pending |
| A12 | PARTIAL | Loopback WS policy, attach/detach/restart denial against synthetic CDP passed; real Qt attach pending |
| A13 | PARTIAL | Real independent managed processes and cleanup tested; stdio EOF/cancellation integration pending |
| A14 | IMPLEMENTED | Explicit web-only native limit documentation; native automation intentionally outside scope |
| A15 | PARTIAL | Skills export/list tested from source; wheel installation pending |
| A16 | NOT RUN | Full real Qt MCP development scenario in tests/test_gui.py |
| A17 | PARTIAL | Reload default off and XDG environment/profile separation exercised; real app-specific profile validation pending |
| A18 | PARTIAL | Multiple negative cases tested; exhaustive adversarial/race tests pending |

## Known limitations and decisions

- Linux Qt only. KDE Wayland compatibility has not been measured. Native system dialogs, full desktop/window screenshots, audio devices and other renderers were deferred in the agreed specification.
- CSS refresh uses Page.reload, not state-preserving HMR. Select uses explicit DOM-assisted input/change events. AX tree is preferred where DOM mapping works; top-level DOM fallback is approximate. Shadow/iframe content not traversed. Qt CDP capability differences may require fixes.
- Evidence directory and temporary profiles are retained intentionally; screenshot cap and diagnostic ring are bounded, but application-owned profile storage is not quota-limited. Logs are best-effort redacted. The server is not a security sandbox.
- No real BatCode integration run; no published Qt/Python compatibility matrix can be claimed before execution. Some acceptance cases require additional targeted tests beyond current suite.

## Reproduction on a normal Linux workstation

```sh
uv lock
uv sync --group gui
uv run pytest -m 'not gui'
xvfb-run -a env QT_QPA_PLATFORM=xcb uv run pytest -m gui
uv run --isolated --no-project --with 'mcp>=1,<2' python scripts/legacy_client.py "$PWD/.venv/bin/python"
uv build
uvx --from "$(ls dist/*.whl)" pywebview-driver-mcp skills list
```

Run GUI tests as non-root with installed Qt system libraries. Then test real KDE Wayland and BatCode in a disposable `--home` profile. The GitHub CI is provided to execute core/GUI tests and build when dependencies are available. Do not mark missing acceptance checks passed on the strength of the synthetic fixture.
