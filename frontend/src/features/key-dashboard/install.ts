import { installScriptPath, type InstallPlatform } from "@/features/key-dashboard/api";

function shellQuote(value: string): string {
  return `'${value.replaceAll("'", "'\"'\"'")}'`;
}

function powershellQuote(value: string): string {
  return `'${value.replaceAll("'", "''")}'`;
}

/** Best guess from the browser; null when it is a phone, tablet, ChromeOS, or unknown. */
export function detectInstallPlatform(
  { userAgent, platform, maxTouchPoints }: Pick<Navigator, "userAgent" | "platform" | "maxTouchPoints">,
): InstallPlatform | null {
  if (/Android|iPhone|iPad|iPod|CrOS/.test(userAgent)) return null;
  if (userAgent.includes("Windows NT")) return "windows";
  // iPadOS asks for desktop sites with a Mac user agent; several touch points give it away.
  if (userAgent.includes("Macintosh")) return maxTouchPoints > 1 ? null : "macos";
  // Chromium and Firefox on Android keep this exact platform when they request desktop sites.
  if (/X11.*Linux/.test(userAgent) && platform !== "Linux armv81") return "linux";
  return null;
}

export function installCommand(platform: InstallPlatform, apiKey: string, origin: string, keepLogin: boolean): string {
  const url = new URL(installScriptPath(platform, new URL(origin).protocol, keepLogin), origin).href;
  const authorization = `Authorization: Bearer ${apiKey}`;
  if (platform === "windows") {
    return `$script = curl.exe -fsS --header ${powershellQuote(authorization)} ${powershellQuote(url)}; if ($LASTEXITCODE -ne 0) { throw 'Download failed' }; & ([ScriptBlock]::Create(($script -join "\`n")))`;
  }
  return `(set -eu; umask 077; installer=$(mktemp); trap 'rm -f "$installer"' EXIT; curl -fsS --header ${shellQuote(authorization)} ${shellQuote(url)} -o "$installer"; bash "$installer")`;
}

export function downloadInstallScript(script: string, platform: InstallPlatform): void {
  const blob = new Blob([script], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `codex-lb-${platform}.${platform === "windows" ? "ps1" : "sh"}`;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function uninstallCommand(platform: InstallPlatform): string {
  if (platform === "windows") {
    return "$codexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex' }; powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $codexDir 'codex-lb-uninstall.ps1')";
  }
  return 'bash "${CODEX_HOME:-$HOME/.codex}/codex-lb-uninstall.sh"';
}
