from __future__ import annotations

import re

_APP_BY_PRODUCT = {
    "codex desktop": "codex_app",
    "codex-tui": "codex_tui",
    "codex_cli_rs": "codex_cli",
    "codex-cli": "codex_cli",
    "codex_exec": "codex_exec",
    "codex_vscode": "codex_vscode",
    "orca_desktop": "orca",
    "claude-cli": "claude_code",
    "opencode": "opencode",
    "mozilla": "browser",
    # SDKs and HTTP libraries do not say which application uses them.
    "openai": "api_client",
    "asyncopenai": "api_client",
    "ai": "api_client",
    "ai-sdk": "api_client",
    "ai-sdk-openai-compatible": "api_client",
    "langchain4j-openai": "api_client",
    "python": "api_client",
    "python-httpx": "api_client",
    "python-requests": "api_client",
    "python-urllib": "api_client",
    "aiohttp": "api_client",
    "node": "api_client",
    "node-fetch": "api_client",
    "undici": "api_client",
    "go-http-client": "api_client",
    "curl": "api_client",
}

# These two Codex hosts also run on behalf of the client named at the end of the
# user agent: `Codex Desktop/1.0 (Mac OS 27; arm64) unknown (codex_exec; 1.0)`.
_APP_BY_HOSTED_CLIENT = {
    "codex_chatgpt_ios_remote": "codex_mobile",
    "codex_chatgpt_android_remote": "codex_mobile",
    "codex_exec": "codex_exec",
    "antigravity ide": "codex_antigravity",
}
# Every product is one token except "Codex Desktop".
_PRODUCT = re.compile(r"codex desktop(?=[/\s(]|$)|[^/\s(]+")
_HOSTED_CLIENT = re.compile(r"([^;()]+);\s*[^()\s][^()]*\)")
_PI_PLATFORM = re.compile(r"\((win32|darwin|linux)\b")
_PI_APP_BY_PLATFORM = {"win32": "pi_windows", "darwin": "pi_macos", "linux": "pi_linux"}


def _hosted_client(text: str) -> str | None:
    # Splitting before matching keeps this linear on a hostile, very long header.
    head, _, tail = text.rpartition("(")
    # A lone comment is the platform, not a client name.
    match = _HOSTED_CLIENT.fullmatch(tail) if ")" in head else None
    return match.group(1).strip() if match else None


def classify_client_app(useragent: str | None) -> str | None:
    """Return a closed display code for the calling app, never text from the user agent."""
    text = (useragent or "").strip().lower()
    if not text:
        return None
    match = _PRODUCT.match(text)
    product = match.group() if match else ""
    if product == "pi":
        platform = _PI_PLATFORM.search(text)
        return _PI_APP_BY_PLATFORM[platform.group(1)] if platform else "pi"
    app = _APP_BY_PRODUCT.get(product, "other")
    if app in ("codex_app", "codex_vscode") and (client := _hosted_client(text)):
        if client in _APP_BY_HOSTED_CLIENT:
            return _APP_BY_HOSTED_CLIENT[client]
        # An unnamed program embedding the Codex app server is not the Codex app.
        if app == "codex_app" and client != "codex desktop":
            return "other"
    return app
