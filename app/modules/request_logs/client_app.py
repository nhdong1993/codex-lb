from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, StringConstraints, TypeAdapter, ValidationError

from app.core.config.settings_cache import get_settings_cache

logger = logging.getLogger(__name__)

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


def client_app_name(useragent: str | None) -> str:
    """The name a custom tag matches: the client a Codex host runs for, else the product."""
    text = (useragent or "").strip().lower()
    product = re.split(r"[/(]", text, maxsplit=1)[0].strip()
    if product in ("codex desktop", "codex_vscode") and (client := _hosted_client(text)):
        return client
    return product


def _tag_match(value: str) -> str:
    name = client_app_name(value)
    if not name or client_app_name(name) != name:
        raise ValueError("Enter an app name or a full user agent that names an app")
    return name


def _tag_label(value: str) -> str:
    # Control characters and the Unicode line and paragraph separators.
    if any(unicodedata.category(char) in ("Cc", "Zl", "Zp") for char in value):
        raise ValueError("Labels must be one line without control characters")
    return value


# Same names as CLIENT_APP_COLORS in frontend/src/features/dashboard/request-log-tags.ts.
ClientAppColor = Literal[
    "red",
    "orange",
    "amber",
    "yellow",
    "lime",
    "green",
    "emerald",
    "teal",
    "cyan",
    "sky",
    "blue",
    "indigo",
    "violet",
    "purple",
    "fuchsia",
    "pink",
    "rose",
    "slate",
]


class ClientAppTag(BaseModel):
    match: Annotated[str, AfterValidator(_tag_match)]
    label: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32), AfterValidator(_tag_label)
    ]
    color: ClientAppColor


def _unique_matches(tags: list[ClientAppTag]) -> list[ClientAppTag]:
    if len({tag.match for tag in tags}) != len(tags):
        raise ValueError("Each app name can have only one tag")
    return tags


ClientAppTags = Annotated[list[ClientAppTag], AfterValidator(_unique_matches)]
_TAGS_ADAPTER: TypeAdapter[list[ClientAppTag]] = TypeAdapter(ClientAppTags)


def parse_client_app_tags(raw: str) -> list[ClientAppTag] | None:
    """The stored tags, or None when this version cannot read them."""
    try:
        return _TAGS_ADAPTER.validate_json(raw)
    except ValidationError:
        # Tags are display hints: an unreadable value must not break request logs.
        logger.warning("Stored client app tags are invalid; using the built-in apps until they are saved again")
        return None


def custom_client_apps(raw: str) -> dict[str, str]:
    """Display code by app name, for `classify_client_app`."""
    return {tag.match: f"custom:{tag.color}:{tag.label}" for tag in parse_client_app_tags(raw) or []}


async def load_custom_client_apps() -> dict[str, str]:
    return custom_client_apps((await get_settings_cache().get()).client_app_tags_json)


def classify_client_app(useragent: str | None, custom: Mapping[str, str]) -> str | None:
    """Return a built-in code or an operator's custom tag, never text from the user agent."""
    text = (useragent or "").strip().lower()
    if not text:
        return None
    if tag := custom.get(client_app_name(text)):
        return tag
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
