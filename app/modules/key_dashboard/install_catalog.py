"""Standalone catalog setup programs embedded in exported client installers."""

UNIX_CATALOG_SETUP = r"""
import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def toml_string(value):
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


codex_dir = Path(sys.argv[1]).resolve()
backup_dir = Path(sys.argv[2])
setup = json.loads((backup_dir / "setup.json").read_text(encoding="utf-8"))
auth = json.loads((backup_dir / "auth.new").read_text(encoding="utf-8"))
request = Request(
    setup["catalog_url"],
    headers={
        "Authorization": "Bearer " + auth["OPENAI_API_KEY"],
        "Accept": "application/json",
        "User-Agent": "codex-lb-installer/1.0",
    },
)
try:
    with build_opener(NoRedirect).open(request, timeout=30) as response:
        catalog = json.loads(response.read().decode("utf-8"))
except HTTPError as exc:
    if exc.code == 403:
        sys.exit("Catalog download forbidden (HTTP 403); check HTTPS and proxy or firewall rules. "
                 "Client files were not replaced.")
    sys.exit("Catalog download failed (HTTP %s); check the key and endpoint." % exc.code)
except (URLError, OSError, ValueError):
    sys.exit("Catalog download failed; check connectivity and the server's JSON catalog.")

if not isinstance(catalog, dict) or not isinstance(catalog.get("models"), list):
    sys.exit("Invalid native model catalog; client files were not replaced.")
models = []
slugs = set()
for entry in catalog["models"]:
    if (not isinstance(entry, dict) or not isinstance(entry.get("slug"), str)
            or not entry["slug"] or entry["slug"] in slugs
            or entry.get("visibility") not in ("list", "hide")
            or not isinstance(entry.get("supported_in_api"), bool)
            or not isinstance(entry.get("prefer_websockets"), bool)):
        sys.exit("Invalid native model entry; client files were not replaced.")
    slugs.add(entry["slug"])
    if entry["visibility"] == "list" and entry["supported_in_api"]:
        models.append(entry)
if not models:
    sys.exit("No usable Codex models for this key; ask the administrator to enable a streaming Responses model.")
listed = {entry["slug"] for entry in models}
model = models[0]["slug"]
skipped = []
for name in setup["preferred_models"]:
    if name in listed:
        model = name
        break
    skipped.append(name)
if skipped:
    print("Skipped models not in this key's catalog: " + ", ".join(json.dumps(name) for name in skipped)
          + "; using " + json.dumps(model) + ".", file=sys.stderr)

catalog_path = codex_dir / "codex-lb-models.json"
(backup_dir / "catalog.new").write_text(
    json.dumps({"models": models}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
config_path = backup_dir / "config.new"
config = (
    "model = " + toml_string(model) + "\n"
    + "model_catalog_json = " + toml_string(str(catalog_path)) + "\n"
    + config_path.read_text(encoding="utf-8")
)
if setup["keep_login"]:
    # Keep the client's credential store so its existing login stays visible to Codex.
    previous = backup_dir / "config.toml"
    for line in previous.read_text(encoding="utf-8", errors="replace").splitlines() if previous.is_file() else ():
        if line.lstrip().startswith("["):
            break
        store = re.fullmatch(r'\s*cli_auth_credentials_store\s*=\s*"(file|keyring|auto)"\s*(?:#.*)?', line)
        if store:
            config = 'cli_auth_credentials_store = "' + store.group(1) + '"\n' + config
            break
config_path.write_text(config, encoding="utf-8")
(backup_dir / "setup.json").unlink()
"""

WINDOWS_CATALOG_SETUP = r"""
$setup = $setupJson | ConvertFrom-Json
$credential = ($auth | ConvertFrom-Json).OPENAI_API_KEY
$useLegacyJson = $PSVersionTable.PSVersion.Major -lt 6
if ($useLegacyJson) { Add-Type -AssemblyName System.Web.Extensions }
try {
    $catalogResponse = Invoke-WebRequest -UseBasicParsing -Uri $setup.catalog_url `
        -Headers @{ Authorization = ('Bearer ' + $credential); Accept = 'application/json' } `
        -UserAgent 'codex-lb-installer/1.0' `
        -MaximumRedirection 0 -TimeoutSec 30
    if ([int]$catalogResponse.StatusCode -ne 200) { throw 'Unexpected catalog status' }
    $catalogText = $null
    if ($null -ne $catalogResponse.RawContentStream) {
        if ($catalogResponse.RawContentStream.CanSeek) { $catalogResponse.RawContentStream.Position = 0 }
        $buffer = [IO.MemoryStream]::new()
        try {
            $catalogResponse.RawContentStream.CopyTo($buffer)
            $catalogText = [Text.UTF8Encoding]::new($false).GetString($buffer.ToArray())
        } finally {
            $buffer.Dispose()
        }
    } else {
        $catalogText = [string]$catalogResponse.Content
    }
    if ($useLegacyJson) {
        $serializer = [Web.Script.Serialization.JavaScriptSerializer]::new()
        $serializer.MaxJsonLength = [int]::MaxValue
        $serializer.RecursionLimit = [int]::MaxValue
        $catalog = $serializer.DeserializeObject($catalogText)
    } else {
        $sr = [IO.StringReader]::new($catalogText)
        $jr = [Newtonsoft.Json.JsonTextReader]::new($sr)
        try {
            $jr.MaxDepth = $null
            $jr.DateParseHandling = [Newtonsoft.Json.DateParseHandling]::None
            $catalog = [Newtonsoft.Json.Linq.JToken]::ReadFrom($jr)
            if ($jr.Read()) { throw 'Trailing JSON content' }
        } finally {
            $jr.Close()
            $sr.Dispose()
        }
    }
} catch {
    if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 403) {
        throw ('Catalog download forbidden (HTTP 403); check HTTPS and proxy or firewall rules. ' +
            'Client files were not replaced.')
    }
    throw 'Catalog download failed; check the key, endpoint, and server JSON catalog. Client files were not replaced.'
}
$slugs = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
$listed = [Collections.Generic.List[string]]::new()
if ($useLegacyJson) {
    if ($catalog -isnot [Collections.Generic.IDictionary[string, object]] -or -not $catalog.ContainsKey('models')) {
        throw 'Invalid native model catalog; client files were not replaced.'
    }
    $rawModels = $catalog['models']
    if ($null -eq $rawModels -or $rawModels -isnot [Array]) {
        throw 'Invalid native model catalog; client files were not replaced.'
    }
    $models = [Collections.Generic.List[object]]::new()
    foreach ($entry in $rawModels) {
        if ($entry -isnot [Collections.Generic.IDictionary[string, object]] `
            -or -not $entry.ContainsKey('slug') -or -not $entry.ContainsKey('visibility') `
            -or -not $entry.ContainsKey('supported_in_api') -or -not $entry.ContainsKey('prefer_websockets')) {
            throw 'Invalid native model entry; client files were not replaced.'
        }
        $entrySlug = $entry['slug']
        $entryVisibility = $entry['visibility']
        $entrySupported = $entry['supported_in_api']
        $entryPreferWs = $entry['prefer_websockets']
        if ($entrySlug -isnot [string] -or [string]::IsNullOrEmpty($entrySlug) -or -not $slugs.Add($entrySlug) `
            -or $entryVisibility -isnot [string] -or $entryVisibility -cnotin @('list', 'hide') `
            -or $entrySupported -isnot [bool] -or $entryPreferWs -isnot [bool]) {
            throw 'Invalid native model entry; client files were not replaced.'
        }
        if ($entryVisibility -ceq 'list' -and $entrySupported) {
            [void]$models.Add($entry)
            [void]$listed.Add($entrySlug)
        }
    }
} else {
    if ($catalog -isnot [Newtonsoft.Json.Linq.JObject] `
        -or -not $catalog.ContainsKey('models') `
        -or $catalog['models'] -isnot [Newtonsoft.Json.Linq.JArray]) {
        throw 'Invalid native model catalog; client files were not replaced.'
    }
    $outModels = [Newtonsoft.Json.Linq.JArray]::new()
    foreach ($entry in $catalog['models']) {
        if ($entry -isnot [Newtonsoft.Json.Linq.JObject] `
            -or -not $entry.ContainsKey('slug') -or -not $entry.ContainsKey('visibility') `
            -or -not $entry.ContainsKey('supported_in_api') -or -not $entry.ContainsKey('prefer_websockets')) {
            throw 'Invalid native model entry; client files were not replaced.'
        }
        $slugTok = $entry['slug']
        $visTok = $entry['visibility']
        $supTok = $entry['supported_in_api']
        $wsTok = $entry['prefer_websockets']
        if ($slugTok.Type -ne [Newtonsoft.Json.Linq.JTokenType]::String `
            -or $visTok.Type -ne [Newtonsoft.Json.Linq.JTokenType]::String `
            -or $supTok.Type -ne [Newtonsoft.Json.Linq.JTokenType]::Boolean `
            -or $wsTok.Type -ne [Newtonsoft.Json.Linq.JTokenType]::Boolean) {
            throw 'Invalid native model entry; client files were not replaced.'
        }
        $entrySlug = [string]$slugTok
        $entryVisibility = [string]$visTok
        $entrySupported = [bool]$supTok
        if ([string]::IsNullOrEmpty($entrySlug) -or -not $slugs.Add($entrySlug) `
            -or $entryVisibility -cnotin @('list', 'hide')) {
            throw 'Invalid native model entry; client files were not replaced.'
        }
        if ($entryVisibility -ceq 'list' -and $entrySupported) {
            [void]$outModels.Add($entry.DeepClone())
            [void]$listed.Add($entrySlug)
        }
    }
}
if ($listed.Count -eq 0) {
    throw 'No usable Codex models for this key; ask the administrator to enable a streaming Responses model.'
}
$model = $listed[0]
$skipped = [Collections.Generic.List[string]]::new()
foreach ($name in @($setup.preferred_models | Where-Object { $_ -is [string] })) {
    if ($listed.Contains($name)) { $model = $name; break }
    [void]$skipped.Add($name)
}
if ($skipped.Count -gt 0) {
    $skippedJson = @($skipped | ForEach-Object { ConvertTo-Json -InputObject $_ -Compress }) -join ', '
    [Console]::Error.WriteLine("Skipped models not in this key's catalog: $skippedJson; using " +
        (ConvertTo-Json -InputObject $model -Compress) + '.')
}
$catalogPath = Join-Path $codexDir 'codex-lb-models.json'
if ($useLegacyJson) {
    $outObj = [Collections.Generic.Dictionary[string, object]]::new()
    $outObj['models'] = $models.ToArray()
    $catalogJson = $serializer.Serialize($outObj)
} else {
    $outRoot = [Newtonsoft.Json.Linq.JObject]::new()
    $outRoot['models'] = $outModels
    $catalogJson = $outRoot.ToString([Newtonsoft.Json.Formatting]::Indented) + "`n"
}
# ConvertTo-Json safely quotes TOML basic strings, including Windows path separators.
$modelJson = ConvertTo-Json -InputObject $model -Compress
$pathJson = ConvertTo-Json -InputObject $catalogPath -Compress
$config = "model = $modelJson`nmodel_catalog_json = $pathJson`n" + $config
if ($setup.keep_login) {
    # Keep the client's credential store so its existing login stays visible to Codex.
    $previousConfig = Join-Path $backupDir 'config.toml'
    $previousLines = @()
    if (Test-Path -LiteralPath $previousConfig) { $previousLines = [IO.File]::ReadAllLines($previousConfig) }
    foreach ($line in $previousLines) {
        if ($line.TrimStart().StartsWith('[')) { break }
        if ($line -cmatch '\A\s*cli_auth_credentials_store\s*=\s*"(file|keyring|auto)"\s*(#.*)?\z') {
            $config = 'cli_auth_credentials_store = "' + $Matches[1] + '"' + "`n" + $config
            break
        }
    }
}
"""
