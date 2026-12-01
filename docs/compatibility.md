# Compatibility

Supported: Linux, PyWebView with the Qt renderer (PySide6), Python 3.11–3.14 for the server. The target application uses its own environment; the server does not import Qt or PyWebView.

| Component | Tested version | Where | Date |
|---|---|---|---|
| pywebview | 6.2.1 | KDE Wayland workstation; Xvfb in CI | 2026-12-01 |
| PySide6 / Qt | 6.12.0 | same | 2026-12-01 |
| Chromium (Qt WebEngine) | 140.0.7339.225 | same | 2026-12-01 |
| mcp SDK (server) | 2.3.0 | Python 3.11, 3.12, 3.13, 3.14 | 2026-12-01 |
| mcp SDK v1 client | latest 1.x | CI and workstation | 2026-12-01 |

On this stack `Accessibility.getFullAXTree`, `Page.reload(ignoreCache)`, `Page.captureScreenshot` with clip, `Input.*` and the `Runtime`, `Log` and `Network` domains all work. If the accessibility domain is unavailable the snapshot falls back to an approximate DOM inspection and says so in `method`.

Not supported: GTK/WebKit, Windows WebView2, macOS WKWebView, native dialogs, iframes and shadow DOM traversal. Other Qt or PyWebView versions may work but are untested. See the [verification report](verification.md).
