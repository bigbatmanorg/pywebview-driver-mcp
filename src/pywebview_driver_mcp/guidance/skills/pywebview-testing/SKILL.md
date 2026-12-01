---
name: pywebview-testing
description: Test real PyWebView applications through user-like interactions, deterministic assertions and evidence. Use for E2E, smoke, regression and visual verification.
---
# PyWebView testing
Define the scenario and expected outcomes before executing it. Use an isolated profile, known fixtures and a managed test instance. Disable automatic reload during a scenario. Discover controls through snapshot; exercise click/fill/press, then assert real rendered state. Verify disk/backend effects independently with the agent's existing tools when appropriate. Capture failure screenshots, console exceptions and process logs. Never loosen assertions merely to pass. Reproduce failures before fixing. Rerun after changes. Record PASS, FAIL, BLOCKED or NOT COVERED per scenario; native dialogs, device behavior, window decorations and OS-level actions are not covered by web screenshots. Do not report a mocked bridge as real E2E evidence. Stop the test instance when done.
