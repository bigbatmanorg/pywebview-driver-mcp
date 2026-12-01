---
name: pywebview-development
description: Develop and debug real PyWebView desktop applications with live reload and MCP UI automation. Use when editing PyWebView, Qt WebEngine, HTML, CSS, JS or Python bridge code.
---
# PyWebView development
1. Inspect the repository's entrypoint, target renderer, assets and profile options. Do not guess its launch command.
2. Call doctor and get_guide(development); launch with explicit argv/cwd, test profile and target selection. Enable auto reload for known source paths if useful.
3. Capture a baseline snapshot and screenshot. Use semantic references or precise locators.
4. Edit source using normal coding tools. Wait for the reload generation to become ready; verify whether the PID changed as expected. Re-snapshot.
5. Interact as a user. Inspect console and process errors, network failures and UI assertions. Compare screenshots for visible changes; do not claim visual correctness from DOM alone.
6. Fix root causes, add deterministic regression tests, run them and repeat. For Python changes, restart rather than monkey-patch the running backend.
7. Pause reload while running deterministic scenarios; resume afterwards if needed. Never bypass permissions, dialogs or disabled states to declare success.
8. Record tested behavior, commands, results, evidence, skipped/native coverage. Stop owned sessions when finished.
