/// <reference types="node" />

import { execFileSync, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { detectInstallPlatform, installCommand } from "@/features/key-dashboard/install";

const CHROME = "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36";
const MAC_SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15";

describe("platform detection", () => {
  it.each([
    ["Windows", `Mozilla/5.0 (Windows NT 10.0; Win64; x64) ${CHROME}`, "Win32", 0, "windows"],
    ["Windows with a touchscreen", `Mozilla/5.0 (Windows NT 10.0; Win64; x64) ${CHROME}`, "Win32", 10, "windows"],
    ["Mac", MAC_SAFARI, "MacIntel", 0, "macos"],
    ["Mac reporting one touch point", MAC_SAFARI, "MacIntel", 1, "macos"],
    ["Linux", `Mozilla/5.0 (X11; Linux x86_64) ${CHROME}`, "Linux x86_64", 0, "linux"],
    ["Ubuntu Firefox", "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:148.0) Gecko/20100101 Firefox/148.0", "Linux x86_64", 0, "linux"],
    ["ARM Linux with a touchscreen", "Mozilla/5.0 (X11; Linux aarch64; rv:148.0) Gecko/20100101 Firefox/148.0", "Linux aarch64", 10, "linux"],
    ["iPhone", "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1", "iPhone", 5, null],
    ["iPad in desktop mode", MAC_SAFARI, "MacIntel", 5, null],
    ["Android", `Mozilla/5.0 (Linux; Android 10; K) ${CHROME}`, "Linux armv81", 5, null],
    ["Android in desktop mode", "Mozilla/5.0 (X11; Linux x86_64; rv:148.0) Gecko/148.0 Firefox/148.0", "Linux armv81", 5, null],
    ["Kindle", "Mozilla/5.0 (Linux; U; en-us; KFAPWI Build/JDQ39) AppleWebKit/535.19 (KHTML, like Gecko) Silk/3.13 Safari/535.19 Silk-Accelerated=true", "Linux armv7l", 5, null],
    ["ChromeOS", `Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) ${CHROME}`, "Linux x86_64", 0, null],
    ["an unknown browser", "Mozilla/5.0 (darwin) AppleWebKit/537.36 (KHTML, like Gecko) jsdom/30.0.1", "", 0, null],
  ] as const)("maps %s", (_name, userAgent, platform, maxTouchPoints, expected) => {
    expect(detectInstallPlatform({ userAgent, platform, maxTouchPoints })).toBe(expected);
  });
});

describe("installer commands", () => {
  it.skipIf(process.platform === "win32")("quotes credentials as data and executes a successfully downloaded script", () => {
    const key = "sk-clb-quote' $(printf INJECTED)";
    const command = installCommand("linux", key, "https://example.test", false);
    const output = execFileSync("bash", ["-c", `
      curl() {
        printf '%s\\n' "$@";
        printf 'printf SETUP_OK' > "\${!#}";
      }
      ${command}
    `], { encoding: "utf8" });
    expect(output).toContain(`Authorization: Bearer ${key}\n`);
    expect(output).toContain("https://example.test/api/key-dashboard/install-script?platform=linux&scheme=https");
    expect(output).toContain("SETUP_OK");
  });

  it.skipIf(process.platform === "win32")("does not execute a partial or failed download", () => {
    const command = installCommand("macos", "test-key", "https://example.test", false);
    const result = spawnSync("bash", ["-c", `
      curl() { printf 'printf SHOULD_NOT_RUN' > "\${!#}"; printf '%s' "\${!#}" >&2; return 22; }
      ${command}
    `], { encoding: "utf8" });
    expect(result.status).toBe(22);
    expect(result.stdout).not.toContain("SHOULD_NOT_RUN");
    expect(existsSync(result.stderr)).toBe(false);
  });

  it("uses literal PowerShell quoting and checks curl.exe before execution", () => {
    const command = installCommand("windows", "sk-quote' $variable", "https://example.test", false);
    expect(command).toContain("'Authorization: Bearer sk-quote'' $variable'");
    expect(command.indexOf("$LASTEXITCODE -ne 0")).toBeLessThan(command.indexOf("[ScriptBlock]::Create"));
    expect(command).toContain('($script -join "`n")');
  });

  it.each(["macos", "linux", "windows"] as const)("preserves the public protocol for %s exports", (platform) => {
    const secure = installCommand(platform, "test-key", "https://example.test:8443", false);
    expect(secure).toContain(`https://example.test:8443/api/key-dashboard/install-script?platform=${platform}&scheme=https`);
    const local = installCommand(platform, "test-key", "http://localhost:2455", false);
    expect(local).toContain(`http://localhost:2455/api/key-dashboard/install-script?platform=${platform}`);
    expect(local).not.toContain("scheme=");
    expect(local).not.toContain("keep_login");
  });

  it.each(["macos", "linux", "windows"] as const)("requests a keep-login installer for %s when opted in", (platform) => {
    const command = installCommand(platform, "test-key", "https://example.test", true);
    expect(command).toContain(`/api/key-dashboard/install-script?platform=${platform}&scheme=https&keep_login=true`);
  });
});
