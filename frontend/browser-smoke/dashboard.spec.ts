import { expect, test, type Locator, type Page } from "@playwright/test";

import { AuthSessionSchema } from "../src/features/auth/schemas";
import { DashboardProjectionsSchema } from "../src/features/dashboard/schemas";
import {
  createAccountSummary,
  createApiKey,
  createDashboardAuthSession,
  createDashboardOverview,
  createDashboardProjections,
  createDashboardSettings,
  createModelSource,
  createRequestLogEntry,
  createRequestLogFilterOptions,
  createRequestLogsResponse,
  createTelemetryConsent,
  createUpstreamProxyAdmin,
} from "../src/test/mocks/factories";

const REQUIRED_API_PATHS = [
  "/api/dashboard-auth/session",
  "/api/dashboard/overview",
  "/api/dashboard/projections",
  "/api/request-logs/options",
  "/api/request-logs",
  "/api/settings/telemetry",
] as const;

async function installMobileContainmentFixtures(page: Page, accounts = [
    createAccountSummary({
      accountId: "acc_primary",
      email: "primary-operator@northstar",
      displayName: "primary-operator@northstar",
      usage: { primaryRemainingPercent: 82, secondaryRemainingPercent: 67 },
    }),
    createAccountSummary({
      accountId: "acc_secondary",
      email: "secondary-operator@northstar",
      displayName: "secondary-operator@northstar",
      usage: { primaryRemainingPercent: 45, secondaryRemainingPercent: 12 },
    }),
  ], extraFixtures: Record<string, unknown> = {}): Promise<void> {
  const fixtures: Record<string, unknown> = {
    "/api/dashboard-auth/session": createDashboardAuthSession({ authenticated: true, passwordRequired: true }),
    "/api/dashboard/overview": createDashboardOverview({ accounts }),
    "/api/dashboard/projections": createDashboardProjections(),
    "/api/request-logs/options": createRequestLogFilterOptions({ accountIds: accounts.map((account) => account.accountId) }),
    "/api/request-logs": createRequestLogsResponse([createRequestLogEntry({ accountId: "acc_primary", requestId: "req_mobile_containment" })], 1, false),
    "/api/settings/telemetry": createTelemetryConsent({ state: "enabled", source: "persisted", active: true }),
    "/api/settings": createDashboardSettings(),
    "/api/accounts": { accounts },
    ...extraFixtures,
  };

  await page.route("**/api/**", async (route) => {
    const payload = fixtures[new URL(route.request().url()).pathname];
    if (payload === undefined) {
      await route.fulfill({
        status: 404,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "not_found", message: "Not found" } }),
      });
      return;
    }
    await route.fulfill({ contentType: "application/json", body: JSON.stringify(payload) });
  });
}

async function acceptTelemetryConsent(page: Page, consentDialog: Locator): Promise<void> {
  const consentDecision = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/settings/telemetry" && response.request().method() === "PUT",
  );
  await consentDialog.getByRole("button", { name: "Keep enabled" }).click();
  expect((await consentDecision).ok()).toBe(true);
  await expect(consentDialog).toBeHidden();
}

async function acceptTelemetryConsentIfShown(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  const consentDialog = page.getByRole("dialog", { name: "Anonymous telemetry" });
  if (await consentDialog.isVisible()) {
    await acceptTelemetryConsent(page, consentDialog);
  }
}

async function openLongSettingsPage(page: Page, scrollTop: number): Promise<void> {
  await page.goto("/settings?section=routing", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
  await acceptTelemetryConsentIfShown(page);
  await expect(page.getByRole("combobox", { name: "Subscription model" })).toBeVisible();

  await page.evaluate((top) => window.scrollTo({ top, behavior: "instant" }), scrollTop);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(scrollTop);
}

test("the built dashboard accepts real backend responses", async ({ page }) => {
  const apiFailures: string[] = [];
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];

  page.on("console", (message) => {
    if (message.type() === "error") {
      consoleErrors.push(message.text());
    }
  });
  page.on("pageerror", (error) => {
    pageErrors.push(error.message);
  });
  page.on("requestfailed", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/api/")) {
      apiFailures.push(`${request.method()} ${path}: ${request.failure()?.errorText ?? "request failed"}`);
    }
  });
  page.on("response", (response) => {
    const path = new URL(response.url()).pathname;
    if (!path.startsWith("/api/")) {
      return;
    }
    if (!response.ok()) {
      apiFailures.push(`${response.request().method()} ${path}: HTTP ${response.status()}`);
    }
  });

  // Intentionally do not register page.route handlers: every response must
  // come from the uvicorn/FastAPI process started by the smoke harness.
  const requiredResponsesPromise = Promise.all(
    REQUIRED_API_PATHS.map((requiredPath) =>
      page.waitForResponse((response) => new URL(response.url()).pathname === requiredPath),
    ),
  );
  await page.goto("/dashboard", { waitUntil: "domcontentloaded" });
  const requiredResponses = await requiredResponsesPromise;

  for (const response of requiredResponses) {
    expect(response.ok(), `${response.request().method()} ${new URL(response.url()).pathname}`).toBe(true);
  }
  const sessionResponse = requiredResponses[0];
  AuthSessionSchema.parse(await sessionResponse.json());
  const projectionsResponse = requiredResponses.find(
    (response) => new URL(response.url()).pathname === "/api/dashboard/projections",
  );
  if (!projectionsResponse) {
    throw new Error("Dashboard projections response was not captured");
  }
  DashboardProjectionsSchema.parse(await projectionsResponse.json());

  // First run against an empty database resolves telemetry consent as
  // undecided/default, so the informed-consent dialog must appear before
  // anything else. Exercise it as a first-class scenario: verify the exact
  // transmitted envelope is rendered, then keep telemetry enabled to unblock
  // the dashboard underneath.
  const consentDialog = page.getByRole("dialog", { name: "Anonymous telemetry" });
  await expect(consentDialog).toBeVisible();
  await expect(consentDialog.getByText('"instance_id"').first()).toBeVisible();
  await acceptTelemetryConsent(page, consentDialog);

  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
  await expect(page.getByText("No accounts connected yet", { exact: true })).toBeVisible();
  await expect(page.getByText("No requests yet", { exact: true })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);

  await page.waitForLoadState("networkidle");
  expect(apiFailures).toEqual([]);
  expect(pageErrors).toEqual([]);
  expect(consoleErrors).toEqual([]);
});

test("dashboard usage donuts stay within supported viewports", async ({ page }) => {
  const viewportCases = [
    { size: { width: 320, height: 568 }, donutColumns: 1 },
    { size: { width: 390, height: 844 }, donutColumns: 1 },
    { size: { width: 1440, height: 900 }, donutColumns: 2 },
  ] as const;

  await installMobileContainmentFixtures(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize(viewportCases[0].size);
  await page.goto("/dashboard", { waitUntil: "networkidle" });

  // Match only the two usage donut headings ("5-Hour Credits" / "Weekly
  // Credits"); the weekly runway card also carries a "Weekly credits pace"
  // h3 now that a null backend pace falls back to the local projection.
  const usageHeadings = page.getByRole("heading", { level: 3 }).filter({ hasText: /Credits$/ });
  await expect(usageHeadings).toHaveCount(2);
  const requestTable = page.getByRole("table").first();
  await expect(requestTable).toBeVisible();

  for (const viewportCase of viewportCases) {
    await page.setViewportSize(viewportCase.size);

    const usageMetrics = await usageHeadings.evaluateAll((headings) =>
      headings.map((heading) => {
        const card = heading.parentElement?.parentElement;
        const row = heading.parentElement?.nextElementSibling;
        const chart = row?.querySelector("svg")?.parentElement;
        const legend = row?.querySelector('[data-testid="donut-legend-list"]');
        if (!card || !row || !chart || !legend) {
          throw new Error("Expected the rendered donut card structure");
        }
        const bounds = (element: Element) => {
          const box = element.getBoundingClientRect();
          return { left: box.left, right: box.right, width: box.width };
        };
        return {
          card: bounds(card),
          row: bounds(row),
          chart: bounds(chart),
          legend: bounds(legend),
          gridColumns: getComputedStyle(card.parentElement!).gridTemplateColumns.split(" ").filter(Boolean).length,
        };
      }),
    );
    const documentMetrics = await page.evaluate(() => ({
      clientWidth: document.documentElement.clientWidth,
      scrollWidth: document.documentElement.scrollWidth,
    }));
    const summaryRight = await page
      .getByTestId("dashboard-account-summary-line")
      .evaluate((element) => element.getBoundingClientRect().right);
    const tableMetrics = await requestTable.evaluate((table) => {
      const scroller = table.closest('[data-slot="table-container"]');
      if (!scroller) {
        throw new Error("Expected the request table's local scroller");
      }
      const box = scroller.getBoundingClientRect();
      return {
        tableScrollWidth: table.scrollWidth,
        scrollerClientWidth: scroller.clientWidth,
        scrollerLeft: box.left,
        scrollerRight: box.right,
        overflowX: getComputedStyle(scroller).overflowX,
      };
    });

    expect(documentMetrics.scrollWidth).toBeLessThanOrEqual(documentMetrics.clientWidth);
    expect(summaryRight).toBeLessThanOrEqual(documentMetrics.clientWidth);
    for (const metrics of usageMetrics) {
      expect(metrics.gridColumns).toBe(viewportCase.donutColumns);
      for (const bounds of [metrics.card, metrics.row, metrics.chart, metrics.legend]) {
        expect(bounds.left).toBeGreaterThanOrEqual(0);
        expect(bounds.right).toBeLessThanOrEqual(documentMetrics.clientWidth);
      }
    }
    expect(tableMetrics.overflowX).toBe("auto");
    expect(tableMetrics.tableScrollWidth).toBeGreaterThan(tableMetrics.scrollerClientWidth);
    expect(tableMetrics.scrollerLeft).toBeGreaterThanOrEqual(0);
    expect(tableMetrics.scrollerRight).toBeLessThanOrEqual(documentMetrics.clientWidth);
  }
});

test("desktop route navigation resets new pages without overriding query, history, or hash scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openLongSettingsPage(page, 400);

  const settingsHeadingTop = await page
    .getByRole("heading", { name: "Settings", exact: true })
    .evaluate((heading) => heading.getBoundingClientRect().top);
  expect(settingsHeadingTop).toBeLessThan(0);

  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard\/overview$/);
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeInViewport();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);

  await page
    .getByRole("navigation", { name: "Dashboard views" })
    .getByRole("link", { name: "Dashboard", exact: true })
    .click();
  await expect(page).toHaveURL(/\/dashboard$/);
  const dashboardHeading = page.getByRole("heading", { name: "Dashboard", exact: true });
  await expect(dashboardHeading).toBeInViewport();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);

  await page.evaluate(() => {
    document.body.style.minHeight = "3000px";
    window.scrollTo({ top: 700, behavior: "instant" });
  });
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(700);
  await page.getByRole("button", { name: "Request Logs", exact: true }).click();
  const conversationsItem = page.getByRole("menuitemradio", { name: "Conversations", exact: true });
  await expect(conversationsItem).toBeVisible();
  const queryScrollTop = await page.evaluate(() => window.scrollY);
  expect(queryScrollTop).toBeGreaterThan(0);
  await conversationsItem.click();
  await expect(page).toHaveURL(/\/dashboard\?view=conversations$/);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(queryScrollTop);

  await page.goBack();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(queryScrollTop);

  await page.goBack();
  await expect(page).toHaveURL(/\/dashboard\/overview$/);
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();

  await page.goBack();
  await expect(page).toHaveURL(/\/settings\?section=routing$/);
  await expect(page.getByRole("heading", { name: "Settings", exact: true })).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(400);

  await page.goto("/firewall", { waitUntil: "domcontentloaded" });
  await expect(page).toHaveURL(/\/settings\?advanced=1#firewall$/);
  const firewallHeading = page.getByRole("heading", { name: "Firewall", exact: true });
  await expect(firewallHeading).toBeInViewport();
});

test("mobile top-level navigation opens the destination heading at the top", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openLongSettingsPage(page, 400);

  await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();

  await expect(page).toHaveURL(/\/dashboard\/overview$/);
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeInViewport();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
});

test("the API key create dialog stays inside supported viewports", async ({ page }) => {
  const viewportCases = [
    { size: { width: 320, height: 568 }, columns: 1 },
    { size: { width: 390, height: 844 }, columns: 1 },
    { size: { width: 1440, height: 900 }, columns: 2 },
  ] as const;

  await page.goto("/apis", { waitUntil: "networkidle" });

  const consentDialog = page.getByRole("dialog", { name: "Anonymous telemetry" });
  if (await consentDialog.isVisible()) {
    await consentDialog.getByRole("button", { name: "Keep enabled" }).click();
    await expect(consentDialog).toBeHidden();
  }

  await expect(page.getByRole("heading", { name: "APIs", exact: true })).toBeVisible();
  const openDialogButton = page.getByRole("button", { name: "Create API Key" });
  const dialog = page.getByRole("dialog", { name: "Create API key" });
  const title = dialog.getByRole("heading", { name: "Create API key" });
  const closeButton = dialog.getByRole("button", { name: "Close" });
  const createButton = dialog.getByRole("button", { name: "Create" });

  for (const viewportCase of viewportCases) {
    await page.setViewportSize(viewportCase.size);
    await openDialogButton.click();

    for (const element of [dialog, title, closeButton, createButton]) {
      const box = await element.boundingBox();
      expect(box).not.toBeNull();
      if (!box) {
        throw new Error("Expected dialog element to have a bounding box");
      }
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.y).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(viewportCase.size.width);
      expect(box.y + box.height).toBeLessThanOrEqual(viewportCase.size.height);
    }

    const scrollRegion = dialog.getByTestId("api-key-create-scroll-region");
    await expect(scrollRegion).toHaveCount(1);
    const initialScrollState = await scrollRegion.evaluate((element) => ({
      clientHeight: element.clientHeight,
      overflowY: getComputedStyle(element).overflowY,
      scrollHeight: element.scrollHeight,
    }));
    expect(initialScrollState.overflowY).toBe("auto");
    expect(initialScrollState.scrollHeight).toBeGreaterThan(initialScrollState.clientHeight);

    const columnCount = await scrollRegion.locator(":scope > div").evaluate((element) =>
      getComputedStyle(element).gridTemplateColumns.split(" ").filter(Boolean).length,
    );
    expect(columnCount).toBe(viewportCase.columns);

    const finalField = dialog.getByRole("spinbutton", { name: "Weekly cost limit ($)" });
    await finalField.scrollIntoViewIfNeeded();
    await expect(finalField).toBeInViewport();
    await expect(title).toBeInViewport();
    await expect(closeButton).toBeInViewport();
    await expect(createButton).toBeInViewport();
    if (viewportCase.columns === 1) {
      expect(await scrollRegion.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
    }

    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  }

  await page.setViewportSize(viewportCases[0].size);
  await openDialogButton.click();
  await expect(dialog).toBeVisible();
  await page.mouse.click(8, Math.floor(viewportCases[0].size.height / 2));
  await expect(dialog).toBeHidden();
});

test("deactivated account actions stay inside list cells and responsive cards", async ({ page }) => {
  const accounts = [
    createAccountSummary({ accountId: "acc_recover", displayName: "Recovery account", status: "deactivated", availableResetCredits: 1 }),
    createAccountSummary({ accountId: "acc_reauth", displayName: "Reauth account", status: "reauth_required" }),
    createAccountSummary({ accountId: "acc_paused", displayName: "Paused account", status: "paused" }),
  ];
  await installMobileContainmentFixtures(page, accounts);
  await page.goto("/dashboard", { waitUntil: "domcontentloaded" });
  await page.getByRole("radio", { name: "View accounts as list" }).click();
  const row = page.getByTestId("account-list-row").filter({ hasText: "Recovery account" });
  await expect(row.getByRole("button", { name: "Resume Recovery account", exact: true })).toBeVisible();
  await expect(row.getByRole("button", { name: "Re-authenticate Recovery account", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Resume Reauth account", exact: true })).toHaveCount(0);
  const actions = row.locator(":scope > div").last();
  await expect.poll(() => actions.evaluate((el) => {
    const parent = el.getBoundingClientRect();
    return Array.from(el.querySelectorAll("button")).every((button) => {
      const box = button.getBoundingClientRect();
      return box.left >= parent.left - 1 && box.right <= parent.right + 1 && box.top >= parent.top - 1 && box.bottom <= parent.bottom + 1;
    });
  })).toBe(true);
  for (const width of [640, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.getByRole("radio", { name: "View accounts as cards" }).click();
    const card = page.getByTestId("dashboard-account-cards").locator(":scope > div").filter({ hasText: "Recovery account" });
    await expect(card.getByRole("button", { name: "Resume", exact: true })).toBeVisible();
    await expect(card.getByRole("button", { name: "Re-auth", exact: true })).toBeVisible();
    await expect.poll(() => card.evaluate((el) => {
      const box = el.getBoundingClientRect();
      return Array.from(el.querySelectorAll("button")).every((button) => {
        const action = button.getBoundingClientRect();
        return action.left >= box.left - 1 && action.right <= box.right + 1;
      });
    })).toBe(true);
  }
});

test("the API key edit dialog keeps Save reachable through one scroll region", async ({ page }) => {
  const created = await page.request.post("/api/api-keys/", { data: { name: "smoke-edit-key" } });
  expect(created.ok()).toBe(true);
  const keyId = ((await created.json()) as { id: string }).id;
  const viewportCases = [
    { width: 320, height: 568, columns: 1 },
    { width: 390, height: 844, columns: 1 },
    { width: 1440, height: 900, columns: 2 },
  ] as const;

  for (const viewportCase of viewportCases) {
    await page.setViewportSize(viewportCase);
    await page.goto(`/apis?selected=${keyId}`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Actions", exact: true }).click();
    await page.getByRole("menuitem", { name: "Edit", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Edit API key" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("textbox", { name: "Name" })).toHaveValue("smoke-edit-key");

    const title = dialog.getByRole("heading", { name: "Edit API key" });
    const closeButton = dialog.getByRole("button", { name: "Close" });
    const saveButton = dialog.getByRole("button", { name: "Save" });
    for (const element of [dialog, title, closeButton, saveButton]) {
      const box = await element.boundingBox();
      if (!box) {
        throw new Error("Expected dialog element to have a bounding box");
      }
      expect(box.y).toBeGreaterThanOrEqual(0);
      expect(box.y + box.height).toBeLessThanOrEqual(viewportCase.height);
    }

    // Nested scrollers trap touch scrolling on phones, so exactly one element may scroll vertically.
    const scrollers = await dialog.evaluate((root) =>
      [root, ...root.querySelectorAll<HTMLElement>("*")]
        .filter((element) => ["auto", "scroll"].includes(getComputedStyle(element).overflowY))
        .map((element) => element.dataset.testid ?? element.className),
    );
    expect(scrollers).toEqual(["api-key-edit-scroll-region"]);
    const scrollRegion = dialog.getByTestId("api-key-edit-scroll-region");
    const columnCount = await scrollRegion.locator(":scope > div").evaluate((element) =>
      getComputedStyle(element).gridTemplateColumns.split(" ").filter(Boolean).length,
    );
    expect(columnCount).toBe(viewportCase.columns);

    const finalField = dialog.getByRole("spinbutton", { name: "Weekly cost limit ($)" });
    await finalField.scrollIntoViewIfNeeded();
    await expect(finalField).toBeInViewport();
    await expect(title).toBeInViewport();
    await expect(saveButton).toBeInViewport();
    if (viewportCase.columns === 1) {
      expect(await scrollRegion.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
    }

    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  }
});

test.describe("on a touch phone", () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } });

  async function swipeUp(page: Page, x: number, y: number, distance: number) {
    const cdp = await page.context().newCDPSession(page);
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
    for (let moved = 20; moved <= distance; moved += 20) {
      await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: y - moved }] });
    }
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await cdp.detach();
  }

  test("a swipe starting on a dropdown trigger scrolls instead of opening the menu", async ({ page }) => {
    const created = await page.request.post("/api/api-keys/", { data: { name: "smoke-touch-key" } });
    expect(created.ok()).toBe(true);
    const keyId = ((await created.json()) as { id: string }).id;
    await page.goto(`/apis?selected=${keyId}`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Actions", exact: true }).tap();
    await page.getByRole("menuitem", { name: "Edit", exact: true }).tap();
    const dialog = page.getByRole("dialog", { name: "Edit API key" });
    await expect(dialog).toBeVisible();

    // An open modal menu hides the dialog from the accessibility tree, so match the trigger by markup.
    const trigger = page.locator('button[aria-haspopup="menu"]', { hasText: "All accounts" });
    await expect(trigger).toBeInViewport();
    const box = await trigger.boundingBox();
    if (!box) {
      throw new Error("Expected the dropdown trigger to have a bounding box");
    }
    await swipeUp(page, Math.round(box.x + box.width / 2), Math.round(box.y + box.height / 2), 240);
    await expect(trigger).toHaveAttribute("aria-expanded", "false");
    await expect(page.getByRole("menu")).toHaveCount(0);
    expect(
      await dialog.getByTestId("api-key-edit-scroll-region").evaluate((element) => element.scrollTop),
    ).toBeGreaterThan(0);

    await trigger.tap();
    await expect(trigger).toHaveAttribute("aria-expanded", "true");
    await expect(page.getByRole("menu")).toBeVisible();
  });

  test("tapping a key in Detail view brings its details into view", async ({ page }) => {
    for (const name of ["smoke-phone-first", "smoke-phone-second"]) {
      const created = await page.request.post("/api/api-keys/", { data: { name } });
      expect(created.ok()).toBe(true);
    }
    await page.goto("/apis", { waitUntil: "networkidle" });
    const item = page.getByRole("button", { name: /smoke-phone-second/ });
    // A stacked selector that scrolls on its own traps page swipes on phones.
    const scrollingAncestors = await item.evaluate((element) => {
      const found: string[] = [];
      for (let node = element.parentElement; node && node !== document.body; node = node.parentElement) {
        if (["auto", "scroll"].includes(getComputedStyle(node).overflowY)) found.push(node.className);
      }
      return found;
    });
    expect(scrollingAncestors).toEqual([]);

    await item.tap();
    const heading = page.getByRole("heading", { name: "smoke-phone-second", level: 2 });
    await expect(heading).toBeInViewport();
    const headerBox = await page.getByRole("banner").boundingBox();
    const headingBox = await heading.boundingBox();
    if (!headerBox || !headingBox) {
      throw new Error("Expected the header and detail heading to have bounding boxes");
    }
    expect(headingBox.y).toBeGreaterThanOrEqual(headerBox.y + headerBox.height);
  });
});

test("the model source edit dialog keeps tool forwarding and save reachable", async ({ page }) => {
  const created = await page.request.post("/api/model-sources/", {
    data: {
      name: "smoke-relay",
      baseUrl: "http://127.0.0.1:9/v1",
      supportsResponses: true,
      models: Array.from({ length: 8 }, (_, index) => ({ model: `smoke/model-${index + 1}` })),
    },
  });
  expect(created.ok()).toBe(true);
  const sourceId = ((await created.json()) as { id: string }).id;

  for (const size of [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(size);
    await page.goto("/settings?section=models", { waitUntil: "domcontentloaded" });
    await acceptTelemetryConsentIfShown(page);
    await page.getByRole("button", { name: "Edit smoke-relay model source" }).click();
    const dialog = page.getByRole("dialog", { name: "Edit model source" });
    await expect(dialog).toBeVisible();

    const box = await dialog.boundingBox();
    if (!box) {
      throw new Error("Expected the model source dialog to have a bounding box");
    }
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(size.height);
    expect(await dialog.evaluate((element) => getComputedStyle(element).overflowY)).toBe("auto");

    const webSearch = dialog.getByRole("checkbox", { name: "Web search" });
    const enableWebSearch = !(await webSearch.isChecked());
    await webSearch.click();
    await expect(webSearch).toBeChecked({ checked: enableWebSearch });

    const update = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === `/api/model-sources/${sourceId}` && response.request().method() === "PATCH",
    );
    await dialog.getByRole("button", { name: "Save" }).click();
    const response = await update;
    expect(response.ok()).toBe(true);
    const sent = response.request().postDataJSON() as { models: { rawMetadataJson: string | null }[] };
    expect(sent.models).toHaveLength(8);
    for (const model of sent.models) {
      // Turning a tool off is stored as an explicit denial, not as its absence.
      const { disabled_tool_types: denied = [], ...declared } = JSON.parse(model.rawMetadataJson ?? "{}") as {
        disabled_tool_types?: string[];
      };
      expect(JSON.stringify(declared).includes("web_search")).toBe(enableWebSearch);
      expect(denied.includes("web_search")).toBe(!enableWebSearch);
    }
    await expect(dialog).toBeHidden();
  }
});

test("the model source editor saves reasoning per model", async ({ page }) => {
  const reasoning = (levels: unknown[], defaultLevel: string) => ({
    supports_reasoning: true,
    supported_reasoning_levels: levels,
    default_reasoning_level: defaultLevel,
  });
  const relayA = reasoning([{ effort: "low", description: "Quick" }, "max"], "max");
  const relayB = reasoning(["none", "high"], "high");
  const created = await page.request.post("/api/model-sources/", {
    data: {
      name: "smoke-reasoning",
      baseUrl: "http://127.0.0.1:9/v1",
      models: [
        { model: "relay/a", rawMetadataJson: JSON.stringify(relayA) },
        { model: "relay/b", rawMetadataJson: JSON.stringify(relayB) },
        { model: "relay/c" },
      ],
    },
  });
  expect(created.ok()).toBe(true);
  const sourceId = ((await created.json()) as { id: string }).id;

  await page.goto("/settings?section=models", { waitUntil: "domcontentloaded" });
  await acceptTelemetryConsentIfShown(page);
  const edit = page.getByRole("button", { name: "Edit smoke-reasoning model source" });
  const dialog = page.getByRole("dialog", { name: "Edit model source" });
  const summary = (model: string, text: string) =>
    dialog.getByRole("button", { name: `Edit reasoning on ${model}: ${text}`, exact: true });
  // The controls open in a popover outside the dialog element.
  const state = (model: string) => page.getByRole("combobox", { name: `Reasoning on ${model}`, exact: true });
  const efforts = (model: string) => page.getByLabel(`Supported reasoning efforts on ${model}`);
  // One 36px control plus the row's 12px padding, whatever its reasoning.
  const expectOneLine = async (row: ReturnType<typeof summary>) =>
    expect(await row.evaluate((button) => button.parentElement?.clientHeight)).toBe(48);
  await edit.click();
  await expectOneLine(summary("relay/a", "max · 2"));
  await expectOneLine(summary("relay/c", "Auto"));
  await expect(page.getByLabel(/(Supported reasoning efforts|Default reasoning effort) on/)).toHaveCount(0);
  await summary("relay/a", "max · 2").click();
  // Mistyping and restoring the list must keep the default in a real browser too.
  await efforts("relay/a").fill("low, maxx");
  await efforts("relay/a").fill("low, max, ultra");
  // Enter must not save the form behind the popover.
  await efforts("relay/a").press("Enter");
  await expect(efforts("relay/a")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(efforts("relay/a")).toBeHidden();
  await expect(summary("relay/a", "max · 3")).toBeFocused();

  await summary("relay/c", "Auto").click();
  await state("relay/c").click();
  await page.getByRole("option", { name: "Off", exact: true }).click();
  // Until its closing animation ends, the option list still takes Escape.
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(summary("relay/c", "Off")).toBeFocused();
  await expectOneLine(summary("relay/c", "Off"));
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();

  await edit.click();
  await expect(summary("relay/a", "max · 3")).toBeVisible();
  await expect(summary("relay/b", "high · 2")).toBeVisible();
  await expect(summary("relay/c", "Off")).toBeVisible();

  const listed = (await (await page.request.get("/api/model-sources/")).json()) as {
    sources: { id: string; models: { model: string; rawMetadataJson: string }[] }[];
  };
  const models = listed.sources.find((source) => source.id === sourceId)?.models ?? [];
  expect(Object.fromEntries(models.map((model) => [model.model, JSON.parse(model.rawMetadataJson)]))).toEqual({
    "relay/a": reasoning([{ effort: "low", description: "Quick" }, "max", "ultra"], "max"),
    "relay/b": relayB,
    "relay/c": { supports_reasoning: false },
  });
});

test("the model source editor saves the context window per model", async ({ page }) => {
  const created = await page.request.post("/api/model-sources/", {
    data: {
      name: "smoke-context",
      baseUrl: "http://127.0.0.1:9/v1",
      models: [
        { model: "relay/a", contextWindow: 131072 },
        { model: "relay/b", contextWindow: 256000 },
        { model: "relay/c" },
      ],
    },
  });
  expect(created.ok()).toBe(true);
  const sourceId = ((await created.json()) as { id: string }).id;
  const context = (dialog: Locator, model: string) =>
    dialog.getByRole("textbox", { name: `Context window for ${model}`, exact: true });
  const expectFits = async (dialog: Locator, width: number) => {
    // The dialog zooms in from 95%, so wait for the settled width.
    await expect
      .poll(async () => Math.abs(((await dialog.boundingBox())?.width ?? 0) - Math.min(1024, width - 32)))
      .toBeLessThanOrEqual(1);
    expect(await dialog.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  };

  for (const size of [
    { width: 1440, height: 900 },
    { width: 768, height: 1024 },
    { width: 390, height: 844 },
  ]) {
    await page.setViewportSize(size);
    await page.goto("/settings?section=models", { waitUntil: "domcontentloaded" });
    await acceptTelemetryConsentIfShown(page);

    await page.getByRole("button", { name: "Add source" }).click();
    const create = page.getByRole("dialog", { name: "Create model source" });
    await expect(create).toBeVisible();
    await expectFits(create, size.width);
    await page.keyboard.press("Escape");
    await expect(create).toBeHidden();

    await page.getByRole("button", { name: "Edit smoke-context model source" }).click();
    const dialog = page.getByRole("dialog", { name: "Edit model source" });
    await expect(context(dialog, "relay/a")).toHaveValue("131072");
    await expectFits(dialog, size.width);
    const widest = context(dialog, "relay/c");
    await widest.fill("2147483647");
    expect(await widest.evaluate((input) => input.scrollWidth <= input.clientWidth)).toBe(true);
    // One 36px control plus the row's 12px padding.
    expect(await widest.evaluate((input) => input.closest("[class*='grid-cols-']")?.clientHeight)).toBe(48);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  }

  await page.setViewportSize({ width: 1440, height: 900 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    await page.goto("/settings?section=models", { waitUntil: "domcontentloaded" });
    await page.getByRole("button", { name: "Edit smoke-context model source" }).click();
    const dialog = page.getByRole("dialog", { name: "Edit model source" });
    await expect(context(dialog, "relay/b")).toHaveValue("256000");
    await expectFits(dialog, 1440);
    // The runner's output folder is temporary; set SMOKE_SCREENSHOT_DIR to keep the pictures.
    const screenshotDir = process.env.SMOKE_SCREENSHOT_DIR;
    if (screenshotDir) {
      await dialog.screenshot({ path: `${screenshotDir}/model-source-context-${colorScheme}.png` });
    }
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  }

  await page.getByRole("button", { name: "Edit smoke-context model source" }).click();
  const dialog = page.getByRole("dialog", { name: "Edit model source" });
  await context(dialog, "relay/b").fill("272000");
  const update = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/api/model-sources/${sourceId}` && response.request().method() === "PATCH",
  );
  await dialog.getByRole("button", { name: "Save" }).click();
  expect((await update).ok()).toBe(true);
  await expect(dialog).toBeHidden();

  const listed = (await (await page.request.get("/api/model-sources/")).json()) as {
    sources: { id: string; models: { model: string; contextWindow: number | null }[] }[];
  };
  const models = listed.sources.find((source) => source.id === sourceId)?.models ?? [];
  expect(Object.fromEntries(models.map((model) => [model.model, model.contextWindow]))).toEqual({
    "relay/a": 131072,
    "relay/b": 272000,
    "relay/c": null,
  });

  await page.getByRole("button", { name: "Edit smoke-context model source" }).click();
  await expect(context(dialog, "relay/a")).toHaveValue("131072");
  await expect(context(dialog, "relay/b")).toHaveValue("272000");
  await expect(context(dialog, "relay/c")).toHaveValue("");
});

test("long Settings lists scroll inside a bounded frame instead of lengthening the page", async ({ page }) => {
  const longLists = (count: number): Record<string, unknown> => {
    const rows = Array.from({ length: count }, (_, index) => String(index + 1).padStart(3, "0"));
    const at = "2026-12-01T00:00:00Z";
    const proxies = createUpstreamProxyAdmin();
    return {
      "/api/settings": createDashboardSettings({
        modelPlanRoutingPolicies: Object.fromEntries(rows.map((row) => [`gpt-smoke-${row}`, ["free"]])),
      }),
      "/api/models": { models: [] },
      "/api/api-keys/": rows.map((row) => createApiKey({ id: `key_${row}`, name: `Key ${row}` })),
      "/api/model-sources/": {
        sources: rows.map((row) => createModelSource({ id: `src_${row}`, name: `Source ${row}` })),
      },
      "/api/firewall/ips": {
        mode: "allowlist_active",
        entries: rows.map((row) => ({ ipAddress: `10.0.0.${Number(row)}`, createdAt: at })),
      },
      "/api/settings/upstream-proxy": {
        ...proxies,
        endpoints: rows.map((row) => ({ ...proxies.endpoints[0], id: `ep_${row}`, name: `Endpoint ${row}` })),
        pools: rows.map((row) => ({ id: `pool_${row}`, name: `Pool ${row}`, isActive: true, endpointIds: [] })),
      },
    };
  };
  // Destination and how many bounded lists it must show.
  const destinations = { "api-keys": 1, routing: 1, network: 3, models: 1 };
  await page.emulateMedia({ reducedMotion: "reduce" });

  for (const size of [{ width: 390, height: 844 }, { width: 768, height: 1024 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(size);
    const heights: Record<number, number[]> = {};
    for (const count of [60, 120]) {
      await page.unrouteAll({ behavior: "ignoreErrors" });
      await installMobileContainmentFixtures(page, undefined, longLists(count));
      heights[count] = [];
      for (const [section, lists] of Object.entries(destinations)) {
        await page.goto(`/settings?section=${section}`, { waitUntil: "networkidle" });
        // Only frames that overflow: an additional-quota list may be short.
        const frames = page.locator(".scroll-frame:visible");
        const overflowing = () =>
          frames.evaluateAll((all) => all.filter((frame) => frame.scrollHeight > frame.clientHeight).length);
        await expect.poll(overflowing, { message: `${section} frames` }).toBe(lists);
        const scrolledFrames = await frames.evaluateAll((all) =>
          all
            .filter((frame) => frame.scrollHeight > frame.clientHeight)
            .map((frame) => {
              const headerTop = () => frame.querySelector("thead")?.getBoundingClientRect().top ?? 0;
              const start = { scrollTop: frame.scrollTop, header: headerTop(), page: window.scrollY };
              frame.scrollTop = 120;
              return {
                height: frame.getBoundingClientRect().height,
                scrolled: frame.scrollTop - start.scrollTop,
                headerShift: Math.abs(headerTop() - start.header),
                pageShift: window.scrollY - start.page,
              };
            }),
        );
        for (const frame of scrolledFrames) {
          expect(frame.height).toBeLessThanOrEqual(Math.min(size.height / 2, 448) + 1);
          expect(frame.scrolled).toBe(120);
          expect(frame.headerShift).toBeLessThanOrEqual(1);
          expect(frame.pageShift).toBe(0);
        }
        const layout = await page.evaluate(() => ({
          height: document.documentElement.scrollHeight,
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        }));
        expect(layout.overflow, `${section} at ${size.width}px`).toBeLessThanOrEqual(0);
        heights[count].push(layout.height);
      }
    }
    expect(heights[120]).toEqual(heights[60]);
  }
});
