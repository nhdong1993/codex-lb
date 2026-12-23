import path from "node:path";
import { mkdir } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";

const outputDir = process.env.SCREENSHOT_DIR ?? "/tmp/codex-key-install-keep-login/screenshots";
const apiKey = "sk-clb-screenshot-key";
const profile = {
  name: "Production client",
  keyPrefix: "sk-clb-screensh…",
  isActive: true,
  createdAt: "2026-08-01T08:00:00Z",
  expiresAt: "2027-08-01T08:00:00Z",
  lastUsedAt: "2026-10-14T03:59:00Z",
  allowedModels: ["gpt-5.6-luna", "gpt-6.1-sol"],
  enforcedModel: null,
  allowedReasoningEfforts: null,
  enforcedReasoningEffort: null,
  enforcedServiceTier: null,
  trafficClass: "foreground",
  transportPolicyOverride: null,
};
const usage = {
  request_count: 9,
  total_tokens: 12_500,
  cached_input_tokens: 2_500,
  total_cost_usd: 0.42,
  limits: [],
  upstream_limits: [],
  account_pool_usage: null,
};

// One unbroken line stresses the expanded preview at narrow widths.
const longScriptLine = `curl --header 'Authorization: Bearer ${apiKey}' ${"https://codex-lb.example/api/key-dashboard/install-script?platform=windows".repeat(4)}`;

const TEXT = {
  en: { apiKey: "API key", open: "Open dashboard", install: "Install", copy: "Copy command", script: "Prefer a script file?", preview: "Preview script", accept: "I understand, continue" },
  vi: { apiKey: "API key", open: "Mở bảng điều khiển", install: "Cài đặt", copy: "Sao chép lệnh", script: "Muốn dùng tệp script?", preview: "Xem trước script", accept: "Tôi hiểu, tiếp tục" },
} as const;
type Language = keyof typeof TEXT;

async function mockApi(page: Page) {
  await page.route("**/api/**", (route) => {
    const pathname = new URL(route.request().url()).pathname;
    // Every API request is fulfilled/aborted here, never forwarded to a backend.
    if (pathname === "/api/key-dashboard/install-script") {
      return route.fulfill({ body: `#!/usr/bin/env bash\n# ${apiKey}\n${longScriptLine}\n`, contentType: "text/plain" });
    }
    const fixtures: Record<string, unknown> = {
      "/api/key-dashboard/profile": profile,
      "/api/key-dashboard/request-logs": { requests: [], total: 0, hasMore: false },
      "/api/key-dashboard/group": { groupName: null, from: "2026-09-14T00:00:00Z", until: "2026-10-14T00:00:00Z", members: [] },
    };
    return pathname in fixtures ? route.fulfill({ json: fixtures[pathname] }) : route.abort();
  });
  await page.route("**/v1/usage", (route) => route.fulfill({ json: usage }));
  await page.route(
    (url) => url.pathname === "/health" || url.pathname === "/health/ready",
    (route) => route.fulfill({ json: { status: "ok" } }),
  );
}

async function openInstall(page: Page, theme: "light" | "dark", width: number, language: Language = "en") {
  const text = TEXT[language];
  await page.setViewportSize({ width, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript(([mode, lng]) => {
    localStorage.setItem("codex-lb-theme", mode);
    localStorage.setItem("codex-lb-key-dashboard-language", lng);
  }, [theme, language]);
  await mockApi(page);
  await page.goto("/key-dashboard", { waitUntil: "domcontentloaded" });
  await page.addStyleTag({
    content: "*, *::before, *::after { animation: none !important; transition: none !important; }",
  });
  await page.getByLabel(text.apiKey).fill(apiKey);
  await page.getByRole("button", { name: text.open }).click();
  await page.getByRole("tab", { name: text.install }).click();
  await expect(page.getByRole("button", { name: text.copy })).toBeVisible();
}

/** True for each system label whose text is fully drawn inside its tile. */
const labelsFit = (page: Page) => page.evaluate(async () => {
  await document.fonts.ready;
  return [...document.querySelectorAll("input[name='install-platform'] + span")].map((tile) => {
    const label = tile.querySelector(":scope > span")!;
    const range = document.createRange();
    range.selectNodeContents(label);
    const text = range.getBoundingClientRect();
    const box = tile.getBoundingClientRect();
    return label.scrollWidth <= label.clientWidth && text.left >= box.left && text.right <= box.right;
  });
});

async function expectNoClipping(page: Page) {
  expect(await labelsFit(page)).toEqual([true, true, true]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

const pickWindows = (page: Page) =>
  page.locator("label").filter({ has: page.getByRole("radio", { name: "Windows" }) }).click();

test.beforeAll(() => mkdir(outputDir, { recursive: true }));

for (const language of ["vi", "en"] as const) {
  for (const theme of ["light", "dark"] as const) {
    for (const width of [1440, 1024, 768, 390, 320]) {
      test(`key install ${language} ${theme} ${width}`, async ({ page }) => {
        await openInstall(page, theme, width, language);
        await expectNoClipping(page);
        if (width === 1440) {
          const box = await page.getByRole("button", { name: TEXT[language].copy }).boundingBox();
          expect(box!.y + box!.height).toBeLessThanOrEqual(900);
        }
        await page.screenshot({ path: path.join(outputDir, `install-${language}-${theme}-${width}.png`), fullPage: true });
      });
    }
  }
  test(`key install windows preview and confirmation ${language} 390`, async ({ page }) => {
    await openInstall(page, "dark", 390, language);
    await pickWindows(page);
    await page.getByText(TEXT[language].script).click();
    await page.getByText(TEXT[language].preview).click();
    await expect(page.getByLabel(TEXT[language].preview)).toBeVisible();
    await expectNoClipping(page);
    await page.screenshot({ path: path.join(outputDir, `install-windows-preview-${language}.png`), fullPage: true });
    await page.getByRole("button", { name: TEXT[language].copy }).click();
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await page.screenshot({ path: path.join(outputDir, `confirm-${language}.png`) });
  });
}

test("key install label check notices a clipped name", async ({ page }) => {
  await openInstall(page, "light", 320);
  await page.addStyleTag({ content: "input[name='install-platform'] + span { padding-inline: 8px !important; }" });
  expect(await labelsFit(page)).toContain(false);
});

for (const theme of ["light", "dark"] as const) {
  test(`key install keeps the chosen system readable under the pointer ${theme}`, async ({ page }) => {
    await openInstall(page, theme, 1440);
    const tile = page.locator("input[name='install-platform']:checked + span");
    const colors = () => tile.evaluate((element) => {
      const style = getComputedStyle(element);
      return [style.color, style.backgroundColor];
    });
    const resting = await colors();
    await tile.hover();
    expect(await colors()).toEqual(resting);
  });
}

for (const [width, height] of [[320, 480], [320, 568], [640, 360]]) {
  test(`key install confirmation can be answered at ${width}x${height}`, async ({ page }) => {
    await openInstall(page, "dark", width, "vi");
    await page.setViewportSize({ width, height });
    const dialog = page.getByRole("alertdialog");
    for (const answer of ["Hủy", TEXT.vi.accept]) {
      await page.getByRole("button", { name: TEXT.vi.copy }).click();
      const box = (await dialog.boundingBox())!;
      expect(box.y).toBeGreaterThanOrEqual(0);
      expect(box.y + box.height).toBeLessThanOrEqual(height);
      await dialog.getByRole("button", { name: answer }).click();
      await expect(dialog).toBeHidden();
    }
  });
}

test.describe("on a Linux desktop", () => {
  test.use({
    userAgent: "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36",
    permissions: ["clipboard-read", "clipboard-write"],
  });

  test("key install detects the system and copies the command for a manual choice", async ({ page }) => {
    await openInstall(page, "light", 1440);
    await expect(page.getByRole("radio", { name: "Linux" })).toBeChecked();
    await expect(page.getByText(/We detected Linux/)).toBeVisible();
    await pickWindows(page);
    await page.getByRole("button", { name: TEXT.en.copy }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: TEXT.en.accept }).click();
    await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toContain("platform=windows");
    await expect(page.getByText(/type “PowerShell”/)).toBeVisible();
    await expect(page.getByText(/Codex configured\./)).toBeVisible();
  });
});

test.describe("in a Vietnamese browser", () => {
  test.use({ locale: "vi-VN", colorScheme: "light" });

  test("key dashboard keeps the language and theme the holder picked", async ({ page }) => {
    await mockApi(page);
    await page.goto("/key-dashboard");
    await expect(page.getByRole("heading", { name: "Xem mức sử dụng API key" })).toBeVisible();
    await page.getByRole("button", { name: "English" }).click();
    await page.getByRole("button", { name: "Switch to dark mode" }).click();
    await page.goto("/key-dashboard?lang=vi");
    await expect(page.getByRole("heading", { name: "View your API key usage" })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect(page.locator("html")).toHaveClass(/dark/);
    expect(await page.evaluate(() => localStorage.getItem("codex-lb-key-dashboard-language"))).toBe("en");
    expect(await page.evaluate(() => localStorage.getItem("codex-lb-language"))).toBeNull();
  });
});
