from __future__ import annotations

import pytest

from app.modules.request_logs.client_app import classify_client_app

pytestmark = pytest.mark.unit

_DESKTOP = "Codex Desktop/0.179.0 (Mac OS 27.2.1; arm64) unknown "
_VSCODE = "codex_vscode/0.177.4 (Windows 10.0.26300; x86_64) unknown "


@pytest.mark.parametrize(
    ("useragent", "expected"),
    [
        (None, None),
        ("   ", None),
        # Shapes seen in production.
        (_DESKTOP + "(Codex Desktop; 26.1215.61830)", "codex_app"),
        ("Codex Desktop/0.153.4 (Mac OS 26.6.2; arm64)", "codex_app"),
        ("Codex Desktop/0.142.4", "codex_app"),
        (_DESKTOP + "(codex_chatgpt_ios_remote; 1.2026.342)", "codex_mobile"),
        (_DESKTOP + "(codex_chatgpt_android_remote; dev)", "codex_mobile"),
        ("Codex Desktop/0.179.0 (Mac OS 27.2.1; arm64) dumb (codex_exec; 0.179.0)", "codex_exec"),
        ("Codex Desktop/0.166.0 (Windows 10.0.26200; x86_64) dumb (nep_studio; 1.0.0)", "other"),
        ("codex-tui/0.179.0 (Windows 10.0.26300; x86_64) Orca/1.4.314 (codex-tui; 0.179.0)", "codex_tui"),
        ("codex_cli_rs/0.179.0", "codex_cli"),
        ("codex-cli/0.179.0", "codex_cli"),
        ("codex_exec/0.179.0 (Mac OS 27.2.1; arm64) unknown (codex_exec; 0.179.0)", "codex_exec"),
        (_VSCODE + "(VS Code; 26.1209.41427)", "codex_vscode"),
        (_VSCODE + "(Antigravity IDE; 26.1212.41730)", "codex_antigravity"),
        (_VSCODE + "(Some New IDE; 1.0)", "codex_vscode"),
        ("orca_desktop/0.179.0 (Windows 10.0.26300; x86_64) unknown (orca_desktop; 0.0.0)", "orca"),
        ("pi (win32 10.0.26300; x64)", "pi_windows"),
        ("pi/1.8.0 (win32; node/v26.13.1; x64)", "pi_windows"),
        ("pi/1.10.0 (linux; bun/1.4.4; x64)", "pi_linux"),
        ("pi (darwin 27.2.0; arm64)", "pi_macos"),
        ("pi/1.0 (browser)", "pi"),
        ("claude-cli/2.1.349 (external, sdk-cli)", "claude_code"),
        ("opencode/latest/2.5.1/acp", "opencode"),
        ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)", "browser"),
        ("OpenAI/Python 3.31.0", "api_client"),
        ("AsyncOpenAI/Python 3.31.0", "api_client"),
        ("Python/3.12 aiohttp/3.14.5", "api_client"),
        ("node", "api_client"),
        ("Go-http-client/2.0", "api_client"),
        ("Android Studio/0.172.0 (Mac OS 13.7.8; x86_64) unknown (Android Studio; 2026.2)", "other"),
        # Product names match as whole tokens, with or without a version.
        ("codex-tui runtime/node", "codex_tui"),
        ("CODEX DESKTOP/1.0", "codex_app"),
        ("codex-tui2/1.0", "other"),
        ("Codex DesktopBeta/1.0", "other"),
        ("pi-probe", "other"),
        ("/1.0", "other"),
        # Only a complete comment at the very end names the hosted client.
        (_VSCODE + "(Antigravity IDE; 26.1) runtime/node", "codex_vscode"),
        (_VSCODE + "(Antigravity IDE; 26.1", "codex_vscode"),
        (_VSCODE + "(Antigravity IDE; 26.1))", "codex_vscode"),
        (_VSCODE + "(Antigravity IDE; )", "codex_vscode"),
        (_VSCODE + "(VS Code; 26.1 (Antigravity IDE; 26.1))", "codex_vscode"),
        (_VSCODE + r"(VS Code; 26.1 \)) (Antigravity IDE; 26.1)", "codex_antigravity"),
        ("curl/8.7.1 (x; y) (codex_exec; 1)", "api_client"),
    ],
)
def test_classify_client_app(useragent: str | None, expected: str | None) -> None:
    assert classify_client_app(useragent) == expected
