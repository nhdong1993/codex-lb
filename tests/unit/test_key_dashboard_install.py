from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from app.core.types import JsonValue
from app.modules.key_dashboard.install import InstallPlatform, build_install_script
from app.modules.key_dashboard.install_restore_windows import WINDOWS_PRIVATE_BACKUP

pytestmark = pytest.mark.unit


def _entry(slug: str = "cd/gpt-6-astra", *, websockets: bool = False) -> dict[str, JsonValue]:
    return {
        "slug": slug,
        "visibility": "list",
        "supported_in_api": True,
        "prefer_websockets": websockets,
        "base_instructions": "Use collaboration tools. Tiếng Việt 😀",
        "multi_agent_version": "v2",
        "supports_parallel_tool_calls": True,
        "experimental_supported_tools": ["namespace"],
        "model_messages": {"instructions_template": "nested metadata {{tools}}"},
    }


@dataclass
class _CatalogServer:
    base_url: str = ""
    payload: JsonValue = field(default_factory=lambda: {"models": [_entry()]})
    status: int = 200
    requests: list[tuple[str, str | None]] = field(default_factory=list)


@pytest.fixture
def catalog_server() -> Iterator[_CatalogServer]:
    state = _CatalogServer()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            state.requests.append((self.path, self.headers.get("Authorization")))
            # Reproduce an edge that rejects generic runtime signatures.
            status = state.status if self.headers.get("User-Agent") == "codex-lb-installer/1.0" else 403
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if state.status == 302:
                self.send_header("Location", state.base_url + "/redirected")
            self.end_headers()
            self.wfile.write(json.dumps(state.payload).encode())

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    state.base_url = f"http://127.0.0.1:{server.server_port}/backend-api/codex"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize("platform", ["macos", "linux"])
@pytest.mark.parametrize("model", [None, "gpt-5.6-sol", 'odd "model"\n$(touch injected)\n\'@\nCODEX_LB_CONFIG\n😀'])
def test_installer_writes_safe_private_files_and_recoverable_backups(
    tmp_path: Path, platform: InstallPlatform, model: str | None, catalog_server: _CatalogServer
) -> None:
    codex_dir = tmp_path / "codex home 'quote' $dollar 😀"
    codex_dir.mkdir()
    (codex_dir / "config.toml").write_text('model = "old-model"\n', encoding="utf-8")
    (codex_dir / "auth.json").write_text('{"old": "auth"}', encoding="utf-8")
    (codex_dir / "codex-lb-models.json").write_text('{"models": []}', encoding="utf-8")
    (codex_dir / "unrelated.txt").write_text("unchanged", encoding="utf-8")
    key = 'sk-clb-test-"$(touch injected)'
    endpoint = catalog_server.base_url
    entry = _entry(model or "cd/gpt-6-astra")
    catalog_server.payload = {"models": [entry, {**_entry("denied"), "visibility": "hide"}]}
    script = build_install_script(
        platform=platform, api_key=key, base_url=endpoint, preferred_models=[model] if model else []
    )
    env = {**os.environ, "CODEX_HOME": str(codex_dir)}

    for _ in range(2):
        result = subprocess.run(
            ["bash"], input=script, text=True, capture_output=True, env=env, cwd=tmp_path, check=True
        )
        assert key not in result.stdout + result.stderr
    config = tomllib.loads((codex_dir / "config.toml").read_text())
    assert config.get("model") == (model or "cd/gpt-6-astra")
    assert "model_catalog_json" not in config
    assert json.loads((codex_dir / "codex-lb-models.json").read_text()) == {"models": [entry]}
    assert config["model_provider"] == "codex-lb"
    assert config["openai_base_url"] == endpoint
    assert config["cli_auth_credentials_store"] == "file"
    assert config["model_providers"]["codex-lb"] == {
        "name": "openai",
        "base_url": endpoint,
        "model_catalog_url": endpoint + "/models?tool_mode=direct",
        "wire_api": "responses",
        "supports_websockets": True,
        "requires_openai_auth": True,
        "http_headers": {"x-codex-lb-install-version": "2"},
    }
    assert json.loads((codex_dir / "auth.json").read_text()) == {"OPENAI_API_KEY": key}
    assert (codex_dir / "unrelated.txt").read_text() == "unchanged"
    assert not (tmp_path / "injected").exists()
    for name in ("auth.json", "config.toml", "codex-lb-models.json"):
        assert stat.S_IMODE((codex_dir / name).stat().st_mode) == 0o600
    backups = list(codex_dir.glob("backup-codex-lb-*"))
    assert len(backups) == 2
    assert any((backup / "config.toml").read_text() == 'model = "old-model"\n' for backup in backups)
    assert any((backup / "auth.json").read_text() == '{"old": "auth"}' for backup in backups)
    assert all(stat.S_IMODE(backup.stat().st_mode) == 0o700 for backup in backups)
    assert any((backup / "codex-lb-models.json").read_text() == '{"models": []}' for backup in backups)
    assert catalog_server.requests == [("/api/key-dashboard/models", f"Bearer {key}")] * 2


def test_installer_defaults_to_user_codex_home(tmp_path: Path, catalog_server: _CatalogServer) -> None:
    env = {name: value for name, value in os.environ.items() if name != "CODEX_HOME"}
    env["HOME"] = str(tmp_path)
    script = build_install_script(
        platform="linux", api_key="own-key", base_url=catalog_server.base_url, preferred_models=[]
    )
    subprocess.run(["bash"], input=script, text=True, capture_output=True, env=env, check=True)
    assert json.loads((tmp_path / ".codex/auth.json").read_text()) == {"OPENAI_API_KEY": "own-key"}


@pytest.mark.parametrize("obstruction", ["symlink", "directory", "backup_failure"])
@pytest.mark.parametrize("target", ["auth.json", "codex-lb-models.json"])
def test_installer_stops_without_replacing_existing_files(tmp_path: Path, obstruction: str, target: str) -> None:
    config = tmp_path / "config.toml"
    config.write_text("original", encoding="utf-8")
    auth = tmp_path / target
    if obstruction == "symlink":
        auth.symlink_to(config)
    elif obstruction == "directory":
        auth.mkdir()
    else:
        auth.write_text("original-auth", encoding="utf-8")
    script = build_install_script(platform="linux", api_key="own-key", base_url="http://localhost", preferred_models=[])
    if obstruction == "backup_failure":
        script = "function cp() { return 1; }\n" + script
    result = subprocess.run(
        ["bash"], input=script, text=True, capture_output=True, env={**os.environ, "CODEX_HOME": str(tmp_path)}
    )
    assert result.returncode != 0
    assert config.read_text() == "original"
    if obstruction == "backup_failure":
        assert auth.read_text() == "original-auth"


def test_powershell_script_has_literal_data_utf8_output_and_private_acl() -> None:
    script = build_install_script(
        platform="windows", api_key="sk-own-key", base_url="https://test", preferred_models=["model\n'@\n😀"]
    )
    script.encode("ascii")
    config = script.split("$config = @'\n", 1)[1].split("\n'@", 1)[0]
    auth = script.split("$auth = @'\n", 1)[1].split("\n'@", 1)[0]
    setup = script.split("$setupJson = @'\n", 1)[1].split("\n'@", 1)[0]
    assert json.loads(setup)["preferred_models"] == ["model\n'@\n😀"]
    assert tomllib.loads(config)["model_provider"] == "codex-lb"
    assert tomllib.loads(config)["model_providers"]["codex-lb"]["http_headers"] == {"x-codex-lb-install-version": "2"}
    assert json.loads(auth) == {"OPENAI_API_KEY": "sk-own-key"}
    assert "[Text.UTF8Encoding]::new($false)" in script
    assert "$fileAcl.SetAccessRuleProtection($true, $false)" in script
    assert script.index("Copy-Item") < script.index("Move-Item")
    assert "Write-Output $auth" not in script
    assert "-MaximumRedirection 0 -TimeoutSec 30" in script
    assert "RawContentStream" in script
    assert "JavaScriptSerializer" in script
    assert "MaxJsonLength = [int]::MaxValue" in script
    assert "RecursionLimit = [int]::MaxValue" in script
    assert "IDictionary[string, object]" in script
    assert ".ContainsKey('models')" in script
    assert "Newtonsoft.Json.JsonTextReader" in script
    assert "MaxDepth = $null" in script
    assert "ConvertFrom-Json -Depth" not in script
    assert "Get-JsonField" not in script
    assert "codex-lb-models.json" in script


@pytest.mark.parametrize(
    "platform",
    [
        "macos",
        "linux",
        pytest.param(
            "windows", marks=pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell unavailable")
        ),
    ],
)
@pytest.mark.parametrize("supports_websockets", [False, True])
def test_installer_refreshes_catalog_without_overriding_assignment_transport(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform, supports_websockets: bool
) -> None:
    script = build_install_script(
        platform=platform,
        api_key="own-key",
        base_url=catalog_server.base_url,
        preferred_models=[],
        supports_websockets=supports_websockets,
    )
    native = _entry("native", websockets=True)
    for models in ([native], [native, _entry()], [_entry()]):
        catalog_server.payload = {"models": [*models]}
        result = _run_lifecycle(script, tmp_path, platform)
        assert result.returncode == 0, result.stdout + result.stderr
        config = tomllib.loads((tmp_path / "config.toml").read_text())
        assert config["model_providers"]["codex-lb"]["supports_websockets"] is supports_websockets
        assert json.loads((tmp_path / "codex-lb-models.json").read_text()) == catalog_server.payload


@pytest.mark.parametrize(
    "failure",
    ["unauthorized", "forbidden", "redirect", "shape", "entry", "empty", "hidden", "unsupported", "bad_key"],
)
def test_catalog_failure_keeps_all_client_files(tmp_path: Path, catalog_server: _CatalogServer, failure: str) -> None:
    for name in ("config.toml", "auth.json", "codex-lb-models.json"):
        (tmp_path / name).write_text("original " + name)
    key = "own-key"
    if failure in {"unauthorized", "forbidden"}:
        catalog_server.status = 401 if failure == "unauthorized" else 403
        catalog_server.payload = {"error": key, "private": "sensitive-edge-response"}
    elif failure == "redirect":
        catalog_server.status = 302
    elif failure == "shape":
        catalog_server.payload = {"data": []}
    elif failure == "entry":
        catalog_server.payload = {"models": [{"slug": "broken"}]}
    elif failure == "empty":
        catalog_server.payload = {"models": []}
    elif failure == "hidden":
        catalog_server.payload = {"models": [{**_entry(), "visibility": "hide"}]}
    elif failure == "unsupported":
        catalog_server.payload = {"models": [{**_entry(), "supported_in_api": False}]}
    elif failure == "bad_key":
        key = "secret\n$(touch injected)\nCODEX_LB_AUTH"
    script = build_install_script(
        platform="linux",
        api_key=key,
        base_url=catalog_server.base_url,
        preferred_models=[],
    )
    result = subprocess.run(
        ["bash"],
        input=script,
        text=True,
        capture_output=True,
        env={**os.environ, "CODEX_HOME": str(tmp_path)},
        cwd=tmp_path,
    )
    assert result.returncode != 0
    assert key not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    assert "sensitive-edge-response" not in result.stdout + result.stderr
    if failure == "forbidden":
        assert "HTTP 403" in result.stderr
        assert "HTTPS and proxy or firewall rules" in result.stderr
    assert not (tmp_path / "injected").exists()
    for name in ("config.toml", "auth.json", "codex-lb-models.json"):
        assert (tmp_path / name).read_text() == "original " + name
    if failure == "redirect":
        assert len(catalog_server.requests) == 1


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell runtime is unavailable")
@pytest.mark.parametrize("failure", [None, "unauthorized", "forbidden", "redirect", "empty", "skipped"])
def test_powershell_catalog_program(tmp_path: Path, catalog_server: _CatalogServer, failure: str | None) -> None:
    model = "custom/'quote' $variable 😀"
    native = _entry("native", websockets=True)
    custom = _entry(model)
    catalog_server.payload = {"models": [native, custom, {**_entry("denied"), "visibility": "hide"}]}
    if failure in {"unauthorized", "forbidden"}:
        catalog_server.status = 401 if failure == "unauthorized" else 403
        catalog_server.payload = {"error": "sk-own-key", "private": "sensitive-edge-response"}
    elif failure == "redirect":
        catalog_server.status = 302
    elif failure == "empty":
        catalog_server.payload = {"models": []}
    preferred = ["denied", "removed", model] if failure == "skipped" else [model]
    script = build_install_script(
        platform="windows", api_key="sk-own-key", base_url=catalog_server.base_url, preferred_models=preferred
    )
    script_path = tmp_path / "install.ps1"
    script_path.write_text(script)
    parse = subprocess.run(
        [
            "pwsh",
            "-NoProfile",
            "-Command",
            "$errors = $null; $tokens = $null; "
            "[void][Management.Automation.Language.Parser]::ParseFile("
            "$env:INSTALL_SCRIPT, [ref]$tokens, [ref]$errors); "
            "if ($errors) { $errors; exit 1 }",
        ],
        env={**os.environ, "INSTALL_SCRIPT": str(script_path)},
        text=True,
        capture_output=True,
    )
    assert parse.returncode == 0, parse.stdout + parse.stderr
    # Execute the exact exported catalog program on Linux PowerShell. Windows ACL
    # setup stays outside this test because WindowsIdentity is platform-specific.
    program = (
        "$ErrorActionPreference = 'Stop'\n$codexDir = $env:INSTALL_HOME\n"
        + script[script.index("$config = @'") : script.index("$utf8 =")]
        + "\nConvertTo-Json -InputObject @{ config = $config; catalog = $catalogJson } -Depth 100\n"
    )
    program_path = tmp_path / "catalog.ps1"
    program_path.write_text(program)
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-File", str(program_path)],
        env={**os.environ, "INSTALL_HOME": str(tmp_path / "Codex 'quoted' 😀")},
        text=True,
        capture_output=True,
    )
    assert "sk-own-key" not in result.stdout + result.stderr
    assert "sensitive-edge-response" not in result.stdout + result.stderr
    if failure and failure != "skipped":
        assert result.returncode != 0
        if failure == "forbidden":
            assert "HTTP 403" in result.stderr
            # PowerShell decorates and wraps exception output for the terminal.
            for term in ("HTTPS", "proxy", "firewall"):
                assert term in result.stderr
        if failure == "redirect":
            assert len(catalog_server.requests) == 1
        return
    assert result.returncode == 0, result.stderr
    if failure == "skipped":
        assert '"denied", "removed"' in result.stderr
    output = json.loads(result.stdout)
    config = tomllib.loads(output["config"])
    assert config["model"] == model
    assert "model_catalog_json" not in config
    assert (
        config["model_providers"]["codex-lb"]["model_catalog_url"]
        == catalog_server.base_url + "/models?tool_mode=direct"
    )
    assert config["model_providers"]["codex-lb"]["supports_websockets"] is True
    assert json.loads(output["catalog"]) == {"models": [native, custom]}


def _find_windows_powershell_51() -> str | None:
    if sys.platform != "win32":
        return None
    return shutil.which("powershell.exe") or shutil.which("powershell")


def _build_deep_large_utf8_catalog_entries(entry_count: int) -> tuple[list[dict[str, JsonValue]], str]:
    deep_nested: dict[str, JsonValue] = {"leaf": "Tiếng Việt 😀"}
    for idx in range(110):
        deep_nested = {f"lvl_{idx}": deep_nested}

    entries: list[dict[str, JsonValue]] = []
    if entry_count >= 1:
        entries.append(
            {
                **_entry("hole2/gpt-6.2-astra", websockets=True),
                # JavaScriptSerializer enforces MaxJsonLength in UTF-16 code units (string.Length).
                # 180,000 repeats -> >2.52M UTF-16 code units (> 2,097,152 default limit) and ~3.6 MB UTF-8.
                "base_instructions": ("Tiếng Việt 🚀 " * 180_000),
                "model_messages": deep_nested,
                "use_responses_lite": True,
                "tool_mode": "code_mode_only",
            }
        )
    if entry_count >= 2:
        entries.append(_entry("vip2/gpt-6.2-sol", websockets=False))

    payload_text = json.dumps({"models": entries}, ensure_ascii=False)
    if entry_count >= 1:
        assert len(payload_text.encode("utf-16-le")) // 2 > 2_097_152
    return entries, payload_text


def _start_charsetless_utf8_catalog_server(payload_text: str) -> tuple[ThreadingHTTPServer, Thread]:
    class CharsetlessLargeUtf8Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = payload_text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), CharsetlessLargeUtf8Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _run_powershell_catalog_slice(
    command_prefix: list[str],
    slice_text: str,
    *,
    tmp_path: Path,
    out_catalog: Path,
    out_config: Path,
    name: str,
) -> subprocess.CompletedProcess[str]:
    program = (
        "$ErrorActionPreference = 'Stop'\n$codexDir = $env:INSTALL_HOME\n"
        + slice_text
        + "\n$enc = [Text.UTF8Encoding]::new($false)\n"
        + "[IO.File]::WriteAllText($env:OUT_CATALOG, $catalogJson, $enc)\n"
        + "[IO.File]::WriteAllText($env:OUT_CONFIG, $config, $enc)\n"
    )
    program_path = tmp_path / name
    # UTF-8 with BOM ensures Windows PowerShell 5.1 reads the script as UTF-8 instead of ANSI.
    program_path.write_text(program, encoding="utf-8-sig")
    return subprocess.run(
        [*command_prefix, str(program_path)],
        env={
            **os.environ,
            "INSTALL_HOME": str(tmp_path / "CodexHome"),
            "OUT_CATALOG": str(out_catalog),
            "OUT_CONFIG": str(out_config),
        },
        text=True,
        capture_output=True,
    )


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell 6+ (pwsh) runtime is unavailable")
@pytest.mark.parametrize("legacy_branch", [False, True])
@pytest.mark.parametrize("entry_count", [0, 1, 2])
def test_powershell_catalog_both_branches_handle_zero_single_multi_deep_and_large_utf8(
    tmp_path: Path, legacy_branch: bool, entry_count: int
) -> None:
    entries, payload_text = _build_deep_large_utf8_catalog_entries(entry_count)
    legacy_shim = r"""
if ($PSVersionTable.PSVersion.Major -ge 6) {
$legacyHarness = @'
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace System.Web.Script.Serialization {
    public class JavaScriptSerializer {
        public int MaxJsonLength { get; set; } = 2097152;
        public int RecursionLimit { get; set; } = 100;

        public object DeserializeObject(string input) {
            if (input == null) throw new ArgumentNullException("input");
            if (input.Length > MaxJsonLength) throw new InvalidOperationException("MaxJsonLength exceeded");
            int idx = 0;
            object value = ParseValue(input, ref idx, 0);
            SkipWs(input, ref idx);
            if (idx != input.Length) throw new ArgumentException("Trailing JSON content");
            return value;
        }

        private void SkipWs(string s, ref int i) {
            while (i < s.Length && (s[i] == ' ' || s[i] == '\t' || s[i] == '\r' || s[i] == '\n')) i++;
        }

        private object ParseValue(string s, ref int i, int depth) {
            if (depth > RecursionLimit) throw new ArgumentException("RecursionLimit exceeded");
            SkipWs(s, ref i);
            if (i >= s.Length) throw new ArgumentException("Unexpected end of JSON");
            char c = s[i];
            if (c == '{') return ParseObject(s, ref i, depth + 1);
            if (c == '[') return ParseArray(s, ref i, depth + 1);
            if (c == '"') return ParseString(s, ref i);
            if (c == 't' && i + 4 <= s.Length && s.Substring(i, 4) == "true") { i += 4; return true; }
            if (c == 'f' && i + 5 <= s.Length && s.Substring(i, 5) == "false") { i += 5; return false; }
            if (c == 'n' && i + 4 <= s.Length && s.Substring(i, 4) == "null") { i += 4; return null; }
            return ParseNumber(s, ref i);
        }

        private Dictionary<string, object> ParseObject(string s, ref int i, int depth) {
            if (depth > RecursionLimit) throw new ArgumentException("RecursionLimit exceeded");
            i++;
            var dict = new Dictionary<string, object>(StringComparer.Ordinal);
            SkipWs(s, ref i);
            if (i < s.Length && s[i] == '}') { i++; return dict; }
            while (true) {
                SkipWs(s, ref i);
                if (i >= s.Length || s[i] != '"') throw new ArgumentException("Expected object key");
                string key = ParseString(s, ref i);
                SkipWs(s, ref i);
                if (i >= s.Length || s[i] != ':') throw new ArgumentException("Expected ':'");
                i++;
                dict[key] = ParseValue(s, ref i, depth);
                SkipWs(s, ref i);
                if (i < s.Length && s[i] == ',') { i++; continue; }
                if (i < s.Length && s[i] == '}') { i++; return dict; }
                throw new ArgumentException("Expected ',' or '}'");
            }
        }

        private object[] ParseArray(string s, ref int i, int depth) {
            if (depth > RecursionLimit) throw new ArgumentException("RecursionLimit exceeded");
            i++;
            var list = new List<object>();
            SkipWs(s, ref i);
            if (i < s.Length && s[i] == ']') { i++; return list.ToArray(); }
            while (true) {
                list.Add(ParseValue(s, ref i, depth));
                SkipWs(s, ref i);
                if (i < s.Length && s[i] == ',') { i++; continue; }
                if (i < s.Length && s[i] == ']') { i++; return list.ToArray(); }
                throw new ArgumentException("Expected ',' or ']'");
            }
        }

        private string ParseString(string s, ref int i) {
            i++;
            var sb = new StringBuilder();
            while (i < s.Length) {
                char c = s[i++];
                if (c == '"') return sb.ToString();
                if (c != '\\') { sb.Append(c); continue; }
                if (i >= s.Length) throw new ArgumentException("Unterminated escape");
                char e = s[i++];
                switch (e) {
                    case '"': sb.Append('"'); break;
                    case '\\': sb.Append('\\'); break;
                    case '/': sb.Append('/'); break;
                    case 'b': sb.Append('\b'); break;
                    case 'f': sb.Append('\f'); break;
                    case 'n': sb.Append('\n'); break;
                    case 'r': sb.Append('\r'); break;
                    case 't': sb.Append('\t'); break;
                    case 'u':
                        if (i + 4 > s.Length) throw new ArgumentException("Invalid unicode escape");
                        sb.Append(
                            (char)int.Parse(
                                s.Substring(i, 4),
                                NumberStyles.HexNumber,
                                CultureInfo.InvariantCulture
                            )
                        );
                        i += 4;
                        break;
                    default: throw new ArgumentException("Invalid escape");
                }
            }
            throw new ArgumentException("Unterminated string");
        }

        private object ParseNumber(string s, ref int i) {
            int start = i;
            if (i < s.Length && s[i] == '-') i++;
            while (i < s.Length && s[i] >= '0' && s[i] <= '9') i++;
            bool isFloat = false;
            if (i < s.Length && s[i] == '.') {
                isFloat = true;
                i++;
                while (i < s.Length && s[i] >= '0' && s[i] <= '9') i++;
            }
            if (i < s.Length && (s[i] == 'e' || s[i] == 'E')) {
                isFloat = true; i++;
                if (i < s.Length && (s[i] == '+' || s[i] == '-')) i++;
                while (i < s.Length && s[i] >= '0' && s[i] <= '9') i++;
            }
            string token = s.Substring(start, i - start);
            if (!isFloat) {
                int iv;
                if (int.TryParse(token, NumberStyles.Integer, CultureInfo.InvariantCulture, out iv)) return iv;
                long lv;
                if (long.TryParse(token, NumberStyles.Integer, CultureInfo.InvariantCulture, out lv)) return lv;
            }
            return double.Parse(token, CultureInfo.InvariantCulture);
        }

        public string Serialize(object obj) {
            var sb = new StringBuilder();
            WriteValue(sb, obj, 0);
            if (sb.Length > MaxJsonLength) throw new InvalidOperationException("MaxJsonLength exceeded");
            return sb.ToString();
        }

        private void WriteValue(StringBuilder sb, object val, int depth) {
            if (depth > RecursionLimit) throw new ArgumentException("RecursionLimit exceeded");
            if (val == null) { sb.Append("null"); return; }
            if (val is bool) { sb.Append(((bool)val) ? "true" : "false"); return; }
            if (val is string) { WriteString(sb, (string)val); return; }
            if (val is int || val is long || val is decimal || val is double || val is float) {
                sb.Append(Convert.ToString(val, CultureInfo.InvariantCulture));
                return;
            }
            if (val is IDictionary<string, object>) {
                sb.Append('{');
                bool first = true;
                foreach (var kv in (IDictionary<string, object>)val) {
                    if (!first) sb.Append(',');
                    first = false;
                    WriteString(sb, kv.Key);
                    sb.Append(':');
                    WriteValue(sb, kv.Value, depth + 1);
                }
                sb.Append('}');
                return;
            }
            if (val is System.Collections.IEnumerable) {
                sb.Append('[');
                bool first = true;
                foreach (var item in (System.Collections.IEnumerable)val) {
                    if (!first) sb.Append(',');
                    first = false;
                    WriteValue(sb, item, depth + 1);
                }
                sb.Append(']');
                return;
            }
            throw new NotSupportedException(val.GetType().FullName);
        }

        private void WriteString(StringBuilder sb, string s) {
            sb.Append('"');
            for (int i = 0; i < s.Length; i++) {
                char c = s[i];
                switch (c) {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\b': sb.Append("\\b"); break;
                    case '\f': sb.Append("\\f"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < 0x20) sb.AppendFormat(CultureInfo.InvariantCulture, "\\u{0:x4}", (int)c);
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
        }
    }
}
'@
Add-Type -TypeDefinition $legacyHarness
}
"""

    pwsh_cmd = ["pwsh", "-NoProfile", "-File"]
    server, thread = _start_charsetless_utf8_catalog_server(payload_text)
    try:
        endpoint = f"http://127.0.0.1:{server.server_port}/backend-api/codex"
        script = build_install_script(
            platform="windows",
            api_key="sk-own-key",
            base_url=endpoint,
            preferred_models=["hole2/gpt-6.2-astra"],
        )
        catalog_slice = script[script.index("$config = @'") : script.index("$utf8 =")]
        if legacy_branch:
            # Emulate the $useLegacyJson PowerShell 5.1 branch under pwsh 6+ using a
            # zero-dependency .NET Dictionary/Array JavaScriptSerializer shim enforcing
            # MaxJsonLength and RecursionLimit. Native Windows PowerShell 5.1 runs
            # unchanged in test_windows_powershell_51_native_catalog_*.
            catalog_slice = legacy_shim + catalog_slice.replace(
                "$useLegacyJson = $PSVersionTable.PSVersion.Major -lt 6",
                "$useLegacyJson = $true",
            ).replace(
                "if ($useLegacyJson) { Add-Type -AssemblyName System.Web.Extensions }",
                "if ($useLegacyJson -and $PSVersionTable.PSVersion.Major -lt 6) "
                "{ Add-Type -AssemblyName System.Web.Extensions }",
            )
        out_catalog = tmp_path / "written-catalog.json"
        out_config = tmp_path / "written-config.toml"
        result = _run_powershell_catalog_slice(
            pwsh_cmd,
            catalog_slice,
            tmp_path=tmp_path,
            out_catalog=out_catalog,
            out_config=out_config,
            name="catalog-branch.ps1",
        )

        # Negative mutation checks on the legacy branch prove the test genuinely catches
        # reverting either MaxJsonLength (2,097,152 UTF-16 code units) or RecursionLimit (100)
        # during catalog deserialization rather than passing vacuously or failing in setup.
        size_mutation_result: subprocess.CompletedProcess[str] | None = None
        depth_mutation_result: subprocess.CompletedProcess[str] | None = None
        if legacy_branch and entry_count == 1:
            size_mutated = catalog_slice.replace(
                "$serializer.MaxJsonLength = [int]::MaxValue",
                "$serializer.MaxJsonLength = 2097152",
            )
            assert size_mutated != catalog_slice
            size_mutation_result = _run_powershell_catalog_slice(
                pwsh_cmd,
                size_mutated,
                tmp_path=tmp_path,
                out_catalog=tmp_path / "mutated-size-catalog.json",
                out_config=tmp_path / "mutated-size-config.toml",
                name="catalog-size-mutation.ps1",
            )
            depth_mutated = catalog_slice.replace(
                "$serializer.RecursionLimit = [int]::MaxValue",
                "$serializer.RecursionLimit = 100",
            )
            assert depth_mutated != catalog_slice
            depth_mutation_result = _run_powershell_catalog_slice(
                pwsh_cmd,
                depth_mutated,
                tmp_path=tmp_path,
                out_catalog=tmp_path / "mutated-depth-catalog.json",
                out_config=tmp_path / "mutated-depth-config.toml",
                name="catalog-depth-mutation.ps1",
            )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    if entry_count == 0:
        assert result.returncode != 0
        assert "No usable Codex models" in result.stderr
        return
    assert result.returncode == 0, result.stderr
    assert json.loads(out_catalog.read_text(encoding="utf-8")) == {"models": entries}
    parsed_config = tomllib.loads(out_config.read_text(encoding="utf-8"))
    assert parsed_config["model"] == "hole2/gpt-6.2-astra"
    assert parsed_config["model_providers"]["codex-lb"]["http_headers"] == {"x-codex-lb-install-version": "2"}

    if legacy_branch and entry_count == 1:
        assert size_mutation_result is not None
        assert size_mutation_result.returncode != 0
        assert "Catalog download failed" in size_mutation_result.stderr
        assert not (tmp_path / "mutated-size-catalog.json").exists()
        assert depth_mutation_result is not None
        assert depth_mutation_result.returncode != 0
        assert "Catalog download failed" in depth_mutation_result.stderr
        assert not (tmp_path / "mutated-depth-catalog.json").exists()


@pytest.mark.skipif(
    _find_windows_powershell_51() is None,
    reason="Windows PowerShell 5.1 (powershell.exe) runtime is unavailable",
)
@pytest.mark.parametrize("entry_count", [0, 1, 2])
def test_windows_powershell_51_native_catalog_handles_zero_single_multi_deep_and_large_utf8(
    tmp_path: Path, entry_count: int
) -> None:
    ps51_exe = _find_windows_powershell_51()
    assert ps51_exe is not None
    ps51_cmd = [ps51_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    entries, payload_text = _build_deep_large_utf8_catalog_entries(entry_count)
    server, thread = _start_charsetless_utf8_catalog_server(payload_text)
    try:
        endpoint = f"http://127.0.0.1:{server.server_port}/backend-api/codex"
        script = build_install_script(
            platform="windows",
            api_key="sk-own-key",
            base_url=endpoint,
            preferred_models=["hole2/gpt-6.2-astra"],
        )
        # Run the UNCHANGED production parser directly against native Windows PowerShell 5.1
        # (real System.Web.Extensions JavaScriptSerializer + Invoke-WebRequest RawContentStream).
        catalog_slice = script[script.index("$config = @'") : script.index("$utf8 =")]
        out_catalog = tmp_path / "ps51-written-catalog.json"
        out_config = tmp_path / "ps51-written-config.toml"
        result = _run_powershell_catalog_slice(
            ps51_cmd,
            catalog_slice,
            tmp_path=tmp_path,
            out_catalog=out_catalog,
            out_config=out_config,
            name="ps51-catalog.ps1",
        )

        size_mutation_result: subprocess.CompletedProcess[str] | None = None
        depth_mutation_result: subprocess.CompletedProcess[str] | None = None
        if entry_count == 1:
            size_mutated = catalog_slice.replace(
                "$serializer.MaxJsonLength = [int]::MaxValue",
                "$serializer.MaxJsonLength = 2097152",
            )
            assert size_mutated != catalog_slice
            size_mutation_result = _run_powershell_catalog_slice(
                ps51_cmd,
                size_mutated,
                tmp_path=tmp_path,
                out_catalog=tmp_path / "ps51-mutated-size-catalog.json",
                out_config=tmp_path / "ps51-mutated-size-config.toml",
                name="ps51-size-mutation.ps1",
            )
            depth_mutated = catalog_slice.replace(
                "$serializer.RecursionLimit = [int]::MaxValue",
                "$serializer.RecursionLimit = 100",
            )
            assert depth_mutated != catalog_slice
            depth_mutation_result = _run_powershell_catalog_slice(
                ps51_cmd,
                depth_mutated,
                tmp_path=tmp_path,
                out_catalog=tmp_path / "ps51-mutated-depth-catalog.json",
                out_config=tmp_path / "ps51-mutated-depth-config.toml",
                name="ps51-depth-mutation.ps1",
            )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    if entry_count == 0:
        assert result.returncode != 0
        assert "No usable Codex models" in result.stderr
        return
    assert result.returncode == 0, result.stderr
    assert json.loads(out_catalog.read_text(encoding="utf-8")) == {"models": entries}
    parsed_config = tomllib.loads(out_config.read_text(encoding="utf-8"))
    assert parsed_config["model"] == "hole2/gpt-6.2-astra"
    assert parsed_config["model_providers"]["codex-lb"]["http_headers"] == {"x-codex-lb-install-version": "2"}

    if entry_count == 1:
        assert size_mutation_result is not None
        assert size_mutation_result.returncode != 0
        assert "Catalog download failed" in size_mutation_result.stderr
        assert not (tmp_path / "ps51-mutated-size-catalog.json").exists()
        assert depth_mutation_result is not None
        assert depth_mutation_result.returncode != 0
        assert "Catalog download failed" in depth_mutation_result.stderr
        assert not (tmp_path / "ps51-mutated-depth-catalog.json").exists()


def _run_lifecycle(
    script: str, home: Path, platform: InstallPlatform, *, uninstall: bool = False
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CODEX_HOME": str(home if not uninstall else home / "wrong-home")}
    if platform == "windows":
        # Execute the exported PowerShell lifecycle on Linux, replacing ONLY the
        # Windows ACL primitives. Native Windows ACL behavior requires Windows.
        script = script.replace(
            WINDOWS_PRIVATE_BACKUP,
            """
$backupName = 'backup-codex-lb-' + [Guid]::NewGuid().ToString('N')
$backupDir = Join-Path $codexDir $backupName
$null = New-Item -ItemType Directory -Path $backupDir
""",
        )
        script = re.sub(r"\$fileAcl = .*?\n}\n", "", script, flags=re.DOTALL)
        path = home / "lifecycle.ps1"
        command = ["pwsh", "-NoProfile", "-File", str(path)]
    else:
        path = home / "lifecycle.sh"
        command = ["bash", str(path)]
    path.write_text(script)
    return subprocess.run(command, text=True, capture_output=True, env=env, timeout=30)


LIFECYCLE_PLATFORMS = [
    "linux",
    pytest.param("windows", marks=pytest.mark.skipif(shutil.which("pwsh") is None, reason="PowerShell unavailable")),
]


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
@pytest.mark.parametrize(
    ("preferred", "expected", "skipped"),
    [
        (["codex-auto-review", "gpt-5.4-mini", "gpt-5.6-luna"], "gpt-5.6-luna", ["codex-auto-review", "gpt-5.4-mini"]),
        (["gpt-5.6-luna", "retired"], "gpt-5.6-luna", []),
        (["retired"], "cd/gpt-6-astra", ["retired"]),
    ],
)
def test_installer_skips_preferred_models_missing_from_catalog(
    tmp_path: Path,
    catalog_server: _CatalogServer,
    platform: InstallPlatform,
    preferred: list[str],
    expected: str,
    skipped: list[str],
) -> None:
    hidden = {**_entry("codex-auto-review"), "visibility": "hide"}
    catalog_server.payload = {"models": [_entry(), hidden, _entry("gpt-5.6-luna")]}
    script = build_install_script(
        platform=platform, api_key="own-key", base_url=catalog_server.base_url, preferred_models=preferred
    )
    result = _run_lifecycle(script, tmp_path, platform)
    assert result.returncode == 0, result.stdout + result.stderr
    assert tomllib.loads((tmp_path / "config.toml").read_text())["model"] == expected
    notice = "Skipped models not in this key's catalog: "
    if skipped:
        names = ", ".join(json.dumps(name) for name in skipped)
        assert f"{notice}{names}; using {json.dumps(expected)}." in result.stderr
    else:
        assert notice not in result.stderr
    assert "own-key" not in result.stdout + result.stderr


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
@pytest.mark.parametrize("has_original", [True, False])
def test_offline_uninstall_restores_baseline_after_reinstall(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform, has_original: bool
) -> None:
    home = tmp_path / "codex 'quoted' $literal 😀"
    home.mkdir()
    suffix = "ps1" if platform == "windows" else "sh"
    uninstaller = home / f"codex-lb-uninstall.{suffix}"
    originals = {
        "config.toml": b'openai_base_url = "http://old.invalid"\r\n',
        "auth.json": b'{"old":"key"}',
        uninstaller.name: b"original script\n",
    }
    if has_original:
        for name, content in originals.items():
            (home / name).write_bytes(content)
    session = home / "sessions" / "chat.jsonl"
    session.parent.mkdir()
    session.write_text("old chat")
    state_path = home / ".codex-lb-install-state.json"
    baseline = None
    for key in ("first-key", "second-key"):
        script = build_install_script(
            platform=platform, api_key=key, base_url=catalog_server.base_url, preferred_models=[]
        )
        result = _run_lifecycle(script, home, platform)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Uninstall offline:" in result.stdout
        config = tomllib.loads((home / "config.toml").read_text())
        assert config["openai_base_url"] == catalog_server.base_url
        assert json.loads((home / "auth.json").read_text())["OPENAI_API_KEY"] == key
        state = json.loads(state_path.read_text())
        if baseline is None:
            baseline = state
        assert state == baseline
    uninstall_script = uninstaller.read_text()
    assert "first-key" not in uninstall_script and "second-key" not in uninstall_script
    (home / "config.toml").write_text("edited after installation")
    catalog_server.status = 401  # Expired key must not prevent offline uninstall.
    request_count = len(catalog_server.requests)
    result = _run_lifecycle(uninstall_script, home, platform, uninstall=True)
    assert result.returncode == 0, result.stdout + result.stderr
    for name, content in originals.items():
        assert (home / name).read_bytes() == content if has_original else not (home / name).exists()
    assert not (home / "codex-lb-models.json").exists()
    assert not state_path.exists()
    assert session.read_text() == "old chat"
    backups = list(home.glob("backup-codex-lb-*"))
    assert any(
        (backup / "config.toml").read_text() == "edited after installation"
        for backup in backups
        if (backup / "config.toml").exists()
    )
    if platform == "linux":
        assert all(stat.S_IMODE(backup.stat().st_mode) == 0o700 for backup in backups)
    result = _run_lifecycle(uninstall_script, home, platform, uninstall=True)
    assert result.returncode == 0, result.stderr
    assert "nothing to restore" in result.stdout
    assert len(catalog_server.requests) == request_count


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
@pytest.mark.parametrize(
    "damage", ["traversal", "schema", "missing", "changed", "backup_link", "target_link", "extra_file", "null_to_file"]
)
def test_damaged_restore_state_blocks_install_and_uninstall(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform, damage: str
) -> None:
    (tmp_path / "config.toml").write_text("original config")
    script = build_install_script(
        platform=platform, api_key="first-key", base_url=catalog_server.base_url, preferred_models=[]
    )
    result = _run_lifecycle(script, tmp_path, platform)
    assert result.returncode == 0, result.stderr
    suffix = "ps1" if platform == "windows" else "sh"
    uninstall_script = (tmp_path / f"codex-lb-uninstall.{suffix}").read_text()
    state_path = tmp_path / ".codex-lb-install-state.json"
    state = json.loads(state_path.read_text())
    original = tmp_path / state["backup"]
    if damage == "traversal":
        state["backup"] = "../outside"
    elif damage == "schema":
        state["version"] = True
    elif damage == "missing":
        (original / "config.toml").unlink()
    elif damage == "changed":
        (original / "config.toml").write_text("corrupt")
    elif damage == "backup_link":
        path = original / "config.toml"
        path.unlink()
        path.symlink_to(tmp_path / "config.toml")
    elif damage == "target_link":
        path = tmp_path / "auth.json"
        path.unlink()
        path.symlink_to(tmp_path / "config.toml")
    elif damage == "extra_file":
        state["files"]["../outside"] = None
    elif damage == "null_to_file":
        (original / "auth.json").write_text("unexpected")
    state_path.write_text(json.dumps(state))
    before = {name: (tmp_path / name).read_bytes() for name in ("config.toml", "auth.json", "codex-lb-models.json")}
    for source, uninstall in ((uninstall_script, True), (script, False)):
        result = _run_lifecycle(source, tmp_path, platform, uninstall=uninstall)
        assert result.returncode != 0
        assert "first-key" not in result.stdout + result.stderr
        for name, content in before.items():
            assert (tmp_path / name).read_bytes() == content
        assert state_path.exists()


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
def test_uninstall_backup_failure_preserves_current_files_and_state(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform
) -> None:
    script = build_install_script(
        platform=platform, api_key="own-key", base_url=catalog_server.base_url, preferred_models=[]
    )
    result = _run_lifecycle(script, tmp_path, platform)
    assert result.returncode == 0, result.stderr
    suffix = "ps1" if platform == "windows" else "sh"
    uninstaller = tmp_path / f"codex-lb-uninstall.{suffix}"
    names = ("config.toml", "auth.json", "codex-lb-models.json", ".codex-lb-install-state.json", uninstaller.name)
    before = {name: (tmp_path / name).read_bytes() for name in names}
    script = uninstaller.read_text()
    if platform == "windows":
        script = "function Copy-Item { throw 'Simulated disk failure' }\n" + script
    else:
        script = script.replace(
            "state = load_state()",
            "def fail(*args):\n    raise OSError('Simulated disk failure')\nshutil.copy2 = fail\nstate = load_state()",
        )
    result = _run_lifecycle(script, tmp_path, platform, uninstall=True)
    assert result.returncode != 0
    for name, content in before.items():
        assert (tmp_path / name).read_bytes() == content


_LOGIN_AUTH = json.dumps(
    {"OPENAI_API_KEY": None, "tokens": {"access_token": "login-access-token", "refresh_token": "rt"}},
    indent=1,
)


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
@pytest.mark.parametrize("auth", ["login", "api_key", "missing"])
def test_keep_login_installer_never_touches_auth_json(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform, auth: str
) -> None:
    original = {"login": _LOGIN_AUTH, "api_key": '{"OPENAI_API_KEY": "sk-old"}'}.get(auth)
    if original is not None:
        (tmp_path / "auth.json").write_text(original)
    script = build_install_script(
        platform=platform, api_key="own-key", base_url=catalog_server.base_url, preferred_models=[], keep_login=True
    )
    result = _run_lifecycle(script, tmp_path, platform)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "own-key" not in result.stdout + result.stderr
    assert "auth.json was not changed" in result.stdout
    if original is None:
        assert not (tmp_path / "auth.json").exists()
    else:
        assert (tmp_path / "auth.json").read_text() == original
    assert not list(tmp_path.glob("backup-codex-lb-*/auth.new"))
    config = tomllib.loads((tmp_path / "config.toml").read_text())
    assert "cli_auth_credentials_store" not in config
    provider = config["model_providers"]["codex-lb"]
    assert provider["requires_openai_auth"] is True
    assert provider["http_headers"] == {
        "x-codex-lb-install-version": "2",
        "x-codex-lb-api-key": "own-key",
    }
    assert stat.S_IMODE((tmp_path / "config.toml").stat().st_mode) == 0o600
    assert catalog_server.requests == [("/api/key-dashboard/models", "Bearer own-key")]


def test_keep_login_header_value_is_inert_toml_data(tmp_path: Path, catalog_server: _CatalogServer) -> None:
    key = 'sk-clb-"quote" } $(touch injected)'
    script = build_install_script(
        platform="linux", api_key=key, base_url=catalog_server.base_url, preferred_models=[], keep_login=True
    )
    result = _run_lifecycle(script, tmp_path, "linux")
    assert result.returncode == 0, result.stderr
    config = tomllib.loads((tmp_path / "config.toml").read_text())
    assert config["model_providers"]["codex-lb"]["http_headers"] == {
        "x-codex-lb-install-version": "2",
        "x-codex-lb-api-key": key,
    }
    assert not (tmp_path / "injected").exists()


def _uninstaller(home: Path, platform: InstallPlatform) -> str:
    return (home / f"codex-lb-uninstall.{'ps1' if platform == 'windows' else 'sh'}").read_text()


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
@pytest.mark.parametrize("had_auth", [False, True])
def test_keep_login_uninstall_leaves_the_client_login(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform, had_auth: bool
) -> None:
    (tmp_path / "config.toml").write_text('model = "old"\n')
    if had_auth:
        (tmp_path / "auth.json").write_text(_LOGIN_AUTH)
    script = build_install_script(
        platform=platform, api_key="own-key", base_url=catalog_server.base_url, preferred_models=[], keep_login=True
    )
    result = _run_lifecycle(script, tmp_path, platform)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads((tmp_path / ".codex-lb-install-state.json").read_text())["files"]["auth.json"] == "unmanaged"
    # The user signs in, or Codex refreshes its login, after setup.
    renewed = '{"tokens": {"access_token": "renewed-login"}}'
    (tmp_path / "auth.json").write_text(renewed)
    result = _run_lifecycle(_uninstaller(tmp_path, platform), tmp_path, platform, uninstall=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "auth.json").read_text() == renewed
    assert (tmp_path / "config.toml").read_text() == 'model = "old"\n'
    assert not (tmp_path / ".codex-lb-install-state.json").exists()


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
def test_api_key_install_after_keep_login_restores_that_login_on_uninstall(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform
) -> None:
    (tmp_path / "auth.json").write_text(_LOGIN_AUTH)
    for keep_login in (True, False):
        if not keep_login:
            (tmp_path / "auth.json").write_text('{"tokens": {"access_token": "renewed-login"}}')
        script = build_install_script(
            platform=platform,
            api_key="own-key",
            base_url=catalog_server.base_url,
            preferred_models=[],
            keep_login=keep_login,
        )
        result = _run_lifecycle(script, tmp_path, platform)
        assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads((tmp_path / "auth.json").read_text()) == {"OPENAI_API_KEY": "own-key"}
    result = _run_lifecycle(_uninstaller(tmp_path, platform), tmp_path, platform, uninstall=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "auth.json").read_text() == '{"tokens": {"access_token": "renewed-login"}}'


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
@pytest.mark.parametrize(
    ("previous", "expected"),
    [
        ('cli_auth_credentials_store = "keyring"  # login lives in the OS keyring\nmodel = "x"\n', "keyring"),
        ('model = "x"\n[profiles.work]\ncli_auth_credentials_store = "keyring"\n', None),
        (None, None),
    ],
)
def test_keep_login_preserves_the_top_level_credential_store(
    tmp_path: Path,
    catalog_server: _CatalogServer,
    platform: InstallPlatform,
    previous: str | None,
    expected: str | None,
) -> None:
    if previous is not None:
        (tmp_path / "config.toml").write_text(previous)
    script = build_install_script(
        platform=platform, api_key="own-key", base_url=catalog_server.base_url, preferred_models=[], keep_login=True
    )
    result = _run_lifecycle(script, tmp_path, platform)
    assert result.returncode == 0, result.stdout + result.stderr
    config = tomllib.loads((tmp_path / "config.toml").read_text())
    assert config.get("cli_auth_credentials_store") == expected
    assert config["model_providers"]["codex-lb"]["http_headers"] == {
        "x-codex-lb-install-version": "2",
        "x-codex-lb-api-key": "own-key",
    }


def test_powershell_keep_login_script_combines_install_version_and_api_key_headers() -> None:
    script = build_install_script(
        platform="windows",
        api_key="sk-keep-login",
        base_url="https://test/backend-api/codex",
        preferred_models=[],
        keep_login=True,
    )
    script.encode("ascii")
    config = script.split("$config = @'\n", 1)[1].split("\n'@", 1)[0]
    parsed = tomllib.loads(config)
    assert parsed["model_providers"]["codex-lb"]["http_headers"] == {
        "x-codex-lb-install-version": "2",
        "x-codex-lb-api-key": "sk-keep-login",
    }


def test_unix_installer_preserves_deep_utf8_gpt62_catalog_and_validates_schema(
    tmp_path: Path,
) -> None:
    from app.modules.proxy.schemas import CodexModelEntry

    rich_entry: dict[str, JsonValue] = {
        "slug": "hole2/gpt-6.2-astra",
        "display_name": "hole2/gpt-6.2-astra",
        "description": "GPT-6.2 Astra Tiếng Việt 🚀",
        "base_instructions": ("Instruction block — tiếng Việt 😀\n" * 400),
        "default_reasoning_level": "low",
        "supported_reasoning_levels": [
            {"effort": "low", "description": "Fast"},
            {"effort": "xhigh", "description": "Max"},
        ],
        "supported_in_api": True,
        "priority": 0,
        "minimal_client_version": None,
        "supports_reasoning_summaries": True,
        "support_verbosity": True,
        "default_verbosity": "low",
        "supports_parallel_tool_calls": True,
        "context_window": 272_000,
        "max_context_window": 872_000,
        "auto_compact_token_limit": 244_800,
        "input_modalities": ["text", "image"],
        "available_in_plans": [],
        "prefer_websockets": True,
        "visibility": "list",
        "truncation_policy": {"mode": "tokens", "limit": 10_000},
        "experimental_supported_tools": ["namespace", "code_mode"],
        "tool_mode": "code_mode_only",
        "multi_agent_version": "v2",
        "multi_agent_reasoning_effort": "xhigh",
        "use_responses_lite": True,
        "apply_patch_tool_type": "freeform",
        "web_search_tool_type": "text_and_image",
        "supports_search_tool": True,
        "supports_image_detail_original": True,
        "comp_hash": "3000",
        "node_repl_auto_review_required": True,
        "service_tiers": ["default", "priority"],
        "additional_speed_tiers": ["fast"],
        "model_messages": {
            "instructions_template": "Keep {{tools}} — Tiếng Việt",
            "level1": {"level2": {"level3": {"level4": ["alpha", "βeta", "🔥"]}}},
        },
    }

    class CharsetlessUtf8Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = json.dumps({"models": [rich_entry]}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            # Deliberately omit charset parameter to verify explicit UTF-8 decoding.
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), CharsetlessUtf8Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        endpoint = f"http://127.0.0.1:{server.server_port}/backend-api/codex"
        script = build_install_script(
            platform="linux",
            api_key="sk-utf8",
            base_url=endpoint,
            preferred_models=["hole2/gpt-6.2-astra"],
        )
        result = _run_lifecycle(script, tmp_path, "linux")
        assert result.returncode == 0, result.stdout + result.stderr
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    catalog = json.loads((tmp_path / "codex-lb-models.json").read_text(encoding="utf-8"))
    assert catalog == {"models": [rich_entry]}
    validated = CodexModelEntry.model_validate(catalog["models"][0])
    assert validated.slug == "hole2/gpt-6.2-astra"
    assert validated.support_verbosity is True
    assert validated.default_verbosity == "low"
    assert validated.model_extra is not None
    assert validated.model_extra["tool_mode"] == "code_mode_only"
    assert validated.model_extra["use_responses_lite"] is True
    assert validated.model_extra["model_messages"]["level1"]["level2"]["level3"]["level4"] == ["alpha", "βeta", "🔥"]


@pytest.mark.parametrize("keep_login", [False, True])
def test_v2_installer_smoothly_upgrades_existing_v1_install_and_preserves_restore_baseline(
    tmp_path: Path, catalog_server: _CatalogServer, keep_login: bool
) -> None:
    # Seed a Codex home that already went through a v1 install (no x-codex-lb-install-version header).
    (tmp_path / "config.toml").write_text('model = "original-before-codex-lb"\n', encoding="utf-8")
    (tmp_path / "auth.json").write_text(_LOGIN_AUTH, encoding="utf-8")

    # Simulate v1 install by stripping the v2 header line from the generated config.
    v1_script = (
        build_install_script(
            platform="linux",
            api_key="v1-key",
            base_url=catalog_server.base_url,
            preferred_models=[],
            keep_login=keep_login,
        )
        .replace('"x-codex-lb-install-version" = "2", ', "")
        .replace('http_headers = { "x-codex-lb-install-version" = "2" }\n', "")
    )
    first = _run_lifecycle(v1_script, tmp_path, "linux")
    assert first.returncode == 0, first.stdout + first.stderr
    v1_config = tomllib.loads((tmp_path / "config.toml").read_text())
    assert "x-codex-lb-install-version" not in v1_config["model_providers"]["codex-lb"].get("http_headers", {})
    v1_state = json.loads((tmp_path / ".codex-lb-install-state.json").read_text())

    # Now upgrade in-place with the v2 installer and updated catalog.
    updated_entry = {**_entry("hole2/gpt-6.2-astra", websockets=True), "use_responses_lite": True}
    catalog_server.payload = {"models": [updated_entry]}
    v2_script = build_install_script(
        platform="linux",
        api_key="v2-key",
        base_url=catalog_server.base_url,
        preferred_models=["hole2/gpt-6.2-astra"],
        keep_login=keep_login,
    )
    second = _run_lifecycle(v2_script, tmp_path, "linux")
    assert second.returncode == 0, second.stdout + second.stderr

    v2_config = tomllib.loads((tmp_path / "config.toml").read_text())
    expected_headers = {"x-codex-lb-install-version": "2"}
    if keep_login:
        expected_headers["x-codex-lb-api-key"] = "v2-key"
        assert (tmp_path / "auth.json").read_text() == _LOGIN_AUTH
    else:
        assert json.loads((tmp_path / "auth.json").read_text()) == {"OPENAI_API_KEY": "v2-key"}
    assert v2_config["model_providers"]["codex-lb"]["http_headers"] == expected_headers
    assert json.loads((tmp_path / "codex-lb-models.json").read_text()) == {"models": [updated_entry]}
    # Restore baseline from before v1 must stay intact.
    assert json.loads((tmp_path / ".codex-lb-install-state.json").read_text()) == v1_state

    # Offline uninstall must still restore the original pre-codex-lb files.
    uninstalled = _run_lifecycle(_uninstaller(tmp_path, "linux"), tmp_path, "linux", uninstall=True)
    assert uninstalled.returncode == 0, uninstalled.stdout + uninstalled.stderr
    assert (tmp_path / "config.toml").read_text() == 'model = "original-before-codex-lb"\n'
    assert (tmp_path / "auth.json").read_text() == _LOGIN_AUTH
    assert not (tmp_path / "codex-lb-models.json").exists()


@pytest.mark.parametrize("keep_login", [False, True])
def test_windows_installer_configures_live_catalog_url_without_static_pin(keep_login: bool) -> None:
    base_url = "https://codex-lb.example/backend-api/codex"
    script = build_install_script(
        platform="windows", api_key="sk-own-key", base_url=base_url, preferred_models=[], keep_login=keep_login
    )
    start = script.index("$config = @'\n") + len("$config = @'\n")
    config = tomllib.loads(script[start : script.index("\n'@", start)])
    assert config["model_providers"]["codex-lb"]["model_catalog_url"] == base_url + "/models?tool_mode=direct"
    assert "model_catalog_json" not in script


@pytest.mark.parametrize("platform", LIFECYCLE_PLATFORMS)
@pytest.mark.parametrize("keep_login", [False, True])
def test_live_installer_upgrades_managed_static_install_and_preserves_restore_baseline(
    tmp_path: Path, catalog_server: _CatalogServer, platform: InstallPlatform, keep_login: bool
) -> None:
    (tmp_path / "config.toml").write_text('model = "original-before-codex-lb"\n', encoding="utf-8")
    (tmp_path / "auth.json").write_text(_LOGIN_AUTH, encoding="utf-8")
    script = build_install_script(
        platform=platform,
        api_key="static-key",
        base_url=catalog_server.base_url,
        preferred_models=[],
        keep_login=keep_login,
    )
    first = _run_lifecycle(script, tmp_path, platform)
    assert first.returncode == 0, first.stdout + first.stderr
    state = json.loads((tmp_path / ".codex-lb-install-state.json").read_text())
    # Rewrite the managed config to the static-pin form written by earlier installers.
    config_path = tmp_path / "config.toml"
    catalog_path = tmp_path / "codex-lb-models.json"
    static_config = re.sub(r"(?m)^model_catalog_url = .*\n", "", config_path.read_text())
    config_path.write_text(f"model_catalog_json = {json.dumps(str(catalog_path))}\n" + static_config)

    updated_entry = _entry("hole2/gpt-6.2-astra")
    catalog_server.payload = {"models": [updated_entry]}
    second = _run_lifecycle(script, tmp_path, platform)
    assert second.returncode == 0, second.stdout + second.stderr

    config = tomllib.loads(config_path.read_text())
    assert "model_catalog_json" not in config
    assert (
        config["model_providers"]["codex-lb"]["model_catalog_url"]
        == catalog_server.base_url + "/models?tool_mode=direct"
    )
    assert json.loads(catalog_path.read_text()) == {"models": [updated_entry]}
    assert json.loads((tmp_path / ".codex-lb-install-state.json").read_text()) == state

    uninstalled = _run_lifecycle(_uninstaller(tmp_path, platform), tmp_path, platform, uninstall=True)
    assert uninstalled.returncode == 0, uninstalled.stdout + uninstalled.stderr
    assert config_path.read_text() == 'model = "original-before-codex-lb"\n'
    assert (tmp_path / "auth.json").read_text() == _LOGIN_AUTH
    assert not catalog_path.exists()
