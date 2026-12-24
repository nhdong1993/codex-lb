import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import type { LimitType, LimitWindowType } from "@/features/api-keys/schemas";
import { useDashboardPreferencesStore } from "@/hooks/use-dashboard-preferences";
import { usePrivacyStore } from "@/hooks/use-privacy";
import {
  createAccountSummary,
  createDashboardOverview,
  createRequestLogEntry,
  createRequestLogsResponse,
} from "@/test/mocks/factories";
import { parseApiKeyUsageWindow } from "@/features/dashboard/schemas";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";
import * as dashboardUtils from "@/features/dashboard/utils";

vi.mock("@/features/dashboard/utils", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/dashboard/utils")>();
  return { ...actual, buildDashboardView: vi.fn(actual.buildDashboardView) };
});

function trackRequests() {
  const urls: URL[] = [];
  server.events.on("request:start", ({ request }) => {
    urls.push(new URL(request.url));
  });
  return urls;
}

function requestLogCalls(urls: URL[]) {
  return urls.filter((url) => url.pathname === "/api/request-logs");
}

afterEach(() => {
  server.events.removeAllListeners();
  usePrivacyStore.setState({ blurred: false });
});

describe("DashboardOverviewPage", () => {
  it("loads only the overview and request-log endpoints and links back to the dashboard", async () => {
    const user = userEvent.setup({ delay: null });
    const urls = trackRequests();

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    expect(await screen.findAllByRole("row")).not.toHaveLength(0);
    const tabs = screen.getByRole("navigation", { name: "Dashboard views" });
    expect(within(tabs).getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
    expect(within(tabs).getByRole("link", { name: "Dashboard" })).not.toHaveAttribute("aria-current");

    const paths = new Set(urls.map((url) => url.pathname));
    expect(paths).toContain("/api/dashboard/overview");
    expect(paths).toContain("/api/request-logs");
    for (const heavy of ["/api/dashboard/projections", "/api/request-logs/options", "/api/conversations"]) {
      expect(paths).not.toContain(heavy);
    }
    expect(requestLogCalls(urls)[0]?.searchParams.get("limit")).toBe("25");
    expect(requestLogCalls(urls)[0]?.searchParams.get("offset")).toBe("0");
    // Neither the page nor the status bar asks for the weekly pace here.
    const overviewCalls = urls.filter((url) => url.pathname === "/api/dashboard/overview");
    expect(overviewCalls).not.toHaveLength(0);
    expect(overviewCalls.every((url) => url.searchParams.get("weeklyPace") === "false")).toBe(true);
    // A deliberately pace-free response must not trigger the browser-side weekly pace projection.
    for (const [, , options] of vi.mocked(dashboardUtils.buildDashboardView).mock.calls) {
      expect(options).toMatchObject({ weeklyPace: false });
    }
    expect(vi.mocked(dashboardUtils.buildDashboardView)).toHaveBeenCalled();

    await user.click(within(tabs).getByRole("link", { name: "Dashboard" }));
    await waitFor(() => expect(window.location.pathname).toBe("/dashboard"));
    const dashboardTabs = await screen.findByRole("navigation", { name: "Dashboard views" });
    expect(within(dashboardTabs).getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
    expect(within(dashboardTabs).getByRole("link", { name: "Overview" })).not.toHaveAttribute("aria-current");
  });

  it("lists API keys most recent first with their last-request age and moves a newly used key to the top on refresh", async () => {
    const user = userEvent.setup({ delay: null });
    const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
    const row = (apiKeyId: string, lastRequestAt: string | undefined) => ({
      apiKeyId,
      name: `${apiKeyId}-name`,
      requestCount: 10,
      errorCount: 0,
      totalTokens: 1_000,
      cachedInputTokens: 0,
      ...(lastRequestAt === undefined ? {} : { lastRequestAt }),
    });
    let refreshed = false;
    server.use(
      http.get("/api/dashboard/overview", () => {
        const rows = refreshed
          ? [row("beta", minutesAgo(0)), row("alpha", minutesAgo(5))]
          : [
              row("alpha", minutesAgo(5)),
              row("beta", minutesAgo(125)),
              row("skewed", new Date(Date.now() + 90_000).toISOString()),
              row("legacy", undefined),
            ];
        return HttpResponse.json(
          createDashboardOverview({ apiKeyUsage: { window: "1h", usedKeyCount: rows.length, rows } }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    const items = () => within(keysSection).getAllByRole("listitem");
    const names = () => items().map((item) => within(item).getByText(/-name$/).textContent);
    await waitFor(() => expect(items()).toHaveLength(4));
    expect(names()).toEqual(["alpha-name", "beta-name", "skewed-name", "legacy-name"]);
    // Keyboard users can reach and scroll the bounded list in every browser.
    expect(within(keysSection).getByTestId("api-keys-scroll")).toHaveAttribute("tabindex", "0");
    expect(within(items()[0]).getByText("5m ago")).toBeInTheDocument();
    expect(within(items()[1]).getByText("2h ago")).toBeInTheDocument();
    expect(within(items()[2]).getByText("just now")).toBeInTheDocument();
    expect(items()[3].textContent).not.toMatch(/ago|just now/);

    refreshed = true;
    await user.click(screen.getByRole("button", { name: "Refresh dashboard" }));
    await waitFor(() => expect(items()).toHaveLength(2));
    expect(names()).toEqual(["beta-name", "alpha-name"]);
    expect(within(items()[0]).getByText("just now")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "API keys in use" })).toBe(keysSection);
  });

  it("switches the API key window through the URL, expands to 25 rows locally and resets on window change", async () => {
    const user = userEvent.setup({ delay: null });
    const makeRows = (count: number, prefix: string) =>
      Array.from({ length: count }, (_, idx) => ({
        apiKeyId: `${prefix}_${idx + 1}`,
        name: `${prefix}-key-${String(idx + 1).padStart(2, "0")}`,
        requestCount: 500 - idx,
        errorCount: idx === 0 ? 5 : 0,
        totalTokens: 100_000 - idx,
        cachedInputTokens: 0,
        lastRequestAt: new Date(Date.now() - idx * 60_000).toISOString(),
      }));
    const requestedWindows: (string | null)[] = [];
    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        requestedWindows.push(win);
        const rows = win === "30m" ? makeRows(2, "halfh") : makeRows(25, win === "8h" ? "eight" : "hour");
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: { window: parseApiKeyUsageWindow(win), usedKeyCount: rows.length + 1, rows },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    expect(await within(keysSection).findByText("hour-key-01")).toBeInTheDocument();
    expect(within(within(keysSection).getAllByRole("listitem")[0]).getByText("5")).toBeInTheDocument();
    expect(within(keysSection).getAllByRole("listitem")).toHaveLength(12);
    await user.click(within(keysSection).getByRole("button", { name: "Show +13 more" }));
    expect(within(keysSection).getAllByRole("listitem")).toHaveLength(25);

    const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
    await user.click(within(windowGroup).getByRole("button", { name: "8h" }));
    expect(await screen.findByText("eight-key-01")).toBeInTheDocument();
    expect(new URLSearchParams(window.location.search).get("apiKeyWindow")).toBe("8h");
    expect(requestedWindows).toContain("8h");
    expect(within(screen.getByRole("region", { name: "API keys in use" })).getAllByRole("listitem")).toHaveLength(12);

    await user.click(within(screen.getByRole("group", { name: "API keys activity window" })).getByRole("button", { name: "30m" }));
    expect(await screen.findByText("halfh-key-01")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Show \+/ })).not.toBeInTheDocument();
  });

  it("offers a translated Today window that sends the browser timezone and labels pending, failed and empty states", async () => {
    const user = userEvent.setup({ delay: null });
    const realResolvedOptions = Intl.DateTimeFormat.prototype.resolvedOptions;
    let zone = "Asia/Ho_Chi_Minh";
    const tzSpy = vi
      .spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions")
      .mockImplementation(function (this: Intl.DateTimeFormat) {
        return { ...realResolvedOptions.call(this), timeZone: zone };
      });
    const todayTimezones: Array<string | null> = [];
    const gate: { release: (() => void) | null } = { release: null };
    let failToday = false;
    server.use(
      http.get("/api/dashboard/overview", async ({ request }) => {
        const params = new URL(request.url).searchParams;
        if (params.get("apiKeyWindow") === "today") {
          todayTimezones.push(params.get("timezone"));
          await new Promise<void>((resolve) => {
            gate.release = resolve;
          });
          if (failToday) {
            return HttpResponse.json({ error: { code: "boom", message: "boom" } }, { status: 500 });
          }
          return HttpResponse.json(
            createDashboardOverview({ apiKeyUsage: { window: "today", usedKeyCount: 0, rows: [] } }),
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              window: "1h",
              usedKeyCount: 1,
              rows: [
                { apiKeyId: "k_1h", name: "one-hour-key", requestCount: 1, errorCount: 0, totalTokens: 10, cachedInputTokens: 0 },
              ],
            },
          }),
        );
      }),
    );

    try {
      window.history.pushState({}, "", "/dashboard/overview");
      renderWithProviders(<App />);
      const section = await screen.findByRole("region", { name: "API keys in use" });
      const group = within(section).getByRole("group", { name: "API keys activity window" });

      await user.click(within(group).getByRole("button", { name: "Today" }));
      expect(new URLSearchParams(window.location.search).get("apiKeyWindow")).toBe("today");
      expect(await within(section).findByText("Showing 1h data · loading Today…")).toBeInTheDocument();
      await waitFor(() => expect(gate.release).not.toBeNull());
      act(() => gate.release?.());
      expect(await within(section).findByText("No API keys used today")).toBeInTheDocument();
      expect(todayTimezones).toEqual(["Asia/Ho_Chi_Minh"]);

      // A timezone change re-keys Today; the retained Today data is called previous data, never "Today data".
      zone = "America/New_York";
      failToday = true;
      gate.release = null;
      await user.click(within(group).getByRole("button", { name: "Today" }));
      expect(await within(section).findByText("Showing previous data · loading Today…")).toBeInTheDocument();
      await waitFor(() => expect(gate.release).not.toBeNull());
      act(() => gate.release?.());
      expect(await within(section).findByText("Showing previous data · Today failed")).toBeInTheDocument();
      expect(todayTimezones).toEqual(["Asia/Ho_Chi_Minh", "America/New_York"]);
      expect(section).not.toHaveTextContent(/(Showing|loading) today/);

      await user.click(within(group).getByRole("button", { name: "1h" }));
      expect(new URLSearchParams(window.location.search).get("apiKeyWindow")).toBeNull();
    } finally {
      tzSpy.mockRestore();
    }
  });

  it("retains same-session overview and keeps the window selector usable when switching to a failing apiKeyWindow", async () => {
    const user = userEvent.setup();
    let fail8h = true;

    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        if (win === "8h" && fail8h) {
          return HttpResponse.json(
            { error: { code: "window_failed", message: "8h overview failed" } },
            { status: 500 },
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              window: win === "8h" ? "8h" : "1h",
              usedKeyCount: 1,
              rows: [
                {
                  apiKeyId: win === "8h" ? "k_8h" : "k_1h",
                  name: win === "8h" ? "eight-hour-recovered" : "one-hour-working",
                  requestCount: 42,
                  errorCount: 0,
                  totalTokens: 12_000,
                  cachedInputTokens: 500,
                },
              ],
            },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    expect(within(keysSection).getByText("one-hour-working")).toBeInTheDocument();

    // Switching to failing 8h MUST retain Activity, Accounts, and the window selector with stale labeling
    const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
    await user.click(within(windowGroup).getByRole("button", { name: "8h" }));

    expect(await screen.findByText("8h overview failed")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Accounts" })).toBeInTheDocument();
    expect(within(keysSection).getByText("Showing 1h data · 8h failed")).toBeInTheDocument();
    expect(within(keysSection).getByText("one-hour-working")).toBeInTheDocument();
    expect(within(windowGroup).getByRole("button", { name: "1h" })).toBeInTheDocument();

    // Operator can recover immediately by selecting 1h right from the card selector
    await user.click(within(windowGroup).getByRole("button", { name: "1h" }));
    await waitFor(() => expect(screen.queryByText("8h overview failed")).not.toBeInTheDocument());
    expect(within(keysSection).queryByText("Showing 1h data · 8h failed")).not.toBeInTheDocument();
    expect(within(keysSection).getByText("one-hour-working")).toBeInTheDocument();

    // Switching again once 8h is healthy loads 8h cleanly
    fail8h = false;
    await user.click(within(windowGroup).getByRole("button", { name: "8h" }));
    expect(await within(keysSection).findByText("eight-hour-recovered")).toBeInTheDocument();
  });

  it("shows API keys in columns with a limit progress cell whose details open by click or Enter", async () => {
    const user = userEvent.setup({ delay: null });
    const limit = (
      id: number,
      limitType: LimitType,
      limitWindow: LimitWindowType,
      currentValue: number,
      maxValue: number,
      modelFilter: string | null = null,
    ) => ({
      id,
      limitType,
      limitWindow,
      currentValue,
      maxValue,
      modelFilter,
      resetAt: "2026-12-31T00:00:00Z",
    });
    const row = (apiKeyId: string, limits: ReturnType<typeof limit>[], clientApps?: string[]) => ({
      apiKeyId,
      name: `${apiKeyId}-name`,
      requestCount: 1_234,
      errorCount: apiKeyId === "hot" ? 3 : 0,
      totalTokens: 4_640_000,
      cachedInputTokens: 0,
      lastRequestAt: new Date(Date.now() - 5 * 60_000).toISOString(),
      limits,
      clientApps,
    });
    const rows = [
      row("hot", [
        limit(1, "total_tokens", "weekly", 40, 100),
        limit(2, "total_tokens", "daily", 95, 100, "gpt-5.1"),
      ], ["pi_windows", "codex_app", "api_client"]),
      row("tiny", [limit(3, "cost_usd", "daily", 19, 20)]),
      row("open", [], []),
      row("edge", [limit(4, "total_tokens", "daily", 896, 1_000)]),
      row("warm", [limit(5, "total_tokens", "weekly", 696, 1_000)]),
      row("exact", [limit(6, "total_tokens", "daily", 58, 100)]),
      row("forever", [limit(7, "total_tokens", "lifetime", 10, 100)]),
    ];
    server.use(
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(createDashboardOverview({ apiKeyUsage: { window: "1h", usedKeyCount: rows.length, rows } })),
      ),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    await waitFor(() => expect(within(keysSection).getAllByRole("listitem")).toHaveLength(7));
    const header = within(keysSection).getByTestId("api-keys-columns");
    for (const label of ["Key", "Apps", "Last used", "Requests", "Tokens", "Errors", "Limit"]) {
      expect(within(header).getByText(label)).toBeInTheDocument();
    }
    const [hot, tiny, open, edge, warm, exact, forever] = within(keysSection).getAllByRole("listitem");
    expect(within(hot).getByText("1.23K")).toBeInTheDocument();
    expect(within(hot).getByText("4.64M")).toBeInTheDocument();
    expect(within(hot).getByText("3")).toBeInTheDocument();

    // App tags keep the server order; no apps or an older backend without the field reads as a dash.
    const apps = (item: HTMLElement) => within(item).getByTestId("api-key-apps");
    expect(Array.from(apps(hot).querySelectorAll("[data-slot=badge]"), (tag) => tag.textContent)).toEqual([
      "Pi Windows",
      "Codex App",
      "API client",
    ]);
    expect(apps(open)).toHaveTextContent("Apps: —");
    expect(apps(tiny)).toHaveTextContent("Apps: —");

    // The worst rule (95% daily) drives the bar; details stay hidden until opened.
    const hotLimit = within(hot).getByRole("button", { name: /95%/ });
    expect(hotLimit).toHaveTextContent("Daily");
    expect(hotLimit).toHaveAttribute("aria-expanded", "false");
    expect(within(hot).getByRole("progressbar", { name: "hot-name limit usage (Daily)" })).toHaveAttribute(
      "aria-valuenow",
      "95",
    );
    expect(within(hot).queryByText(/gpt-5\.1/)).not.toBeInTheDocument();
    await user.click(hotLimit);
    expect(hotLimit).toHaveAttribute("aria-expanded", "true");
    expect(within(hot).getByText(/Daily · gpt-5\.1: 95 \/ 100 \(95%\)/)).toBeInTheDocument();
    expect(within(hot).getByText(/Weekly: 40 \/ 100 \(40%\)/)).toBeInTheDocument();

    const tinyLimit = within(tiny).getByRole("button", { name: /95%/ });
    tinyLimit.focus();
    await user.keyboard("{Enter}");
    expect(within(tiny).getByText(/\$0\.000019 \/ \$0\.00002/)).toBeInTheDocument();

    expect(within(open).queryByRole("button")).not.toBeInTheDocument();
    expect(within(open).getAllByText("—")).toHaveLength(2);

    // Colors follow the raw ratio: 89.6% stays orange and 69.6% stays primary; labels never round up.
    const barFill = (item: HTMLElement) => within(item).getByRole("progressbar").firstElementChild as HTMLElement;
    expect(within(edge).getByRole("button", { name: /89%/ })).toBeInTheDocument();
    expect(barFill(edge)).toHaveClass("bg-orange-500");
    expect(barFill(within(keysSection).getAllByRole("listitem")[0])).toHaveClass("bg-red-500");
    expect(within(warm).getByRole("button", { name: /69%/ })).toBeInTheDocument();
    expect(barFill(warm)).toHaveClass("bg-primary");
    // Whole percentages stay exact: 58/100 is 58%, not 57%.
    expect(within(exact).getByRole("button", { name: /58%/ })).toBeInTheDocument();

    // Lifetime uses a short label in the cell; the details keep the full "(no reset)" wording.
    const foreverLimit = within(forever).getByRole("button", { name: /10%/ });
    expect(foreverLimit).toHaveTextContent(/Lifetime$/);
    await user.click(foreverLimit);
    expect(within(forever).getByText(/Lifetime \(no reset\): 10 \/ 100 \(10%\)/)).toBeInTheDocument();
  });

  it("writes the timeframe to the URL and refetches the overview for it", async () => {
    const user = userEvent.setup({ delay: null });
    const urls = trackRequests();

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const group = await screen.findByRole("group", { name: "Timeframe" });
    await user.click(within(group).getByRole("button", { name: "30d" }));

    await waitFor(() => expect(new URLSearchParams(window.location.search).get("overviewTimeframe")).toBe("30d"));
    await waitFor(() =>
      expect(urls.some((url) => url.pathname === "/api/dashboard/overview" && url.searchParams.get("timeframe") === "30d")).toBe(true),
    );
  });

  it("pages like the dashboard log and sends the status sets for each filter", async () => {
    const user = userEvent.setup({ delay: null });
    const urls = trackRequests();
    server.use(
      http.get("/api/request-logs", ({ request }) => {
        const params = new URL(request.url).searchParams;
        const limit = Number(params.get("limit"));
        const offset = Number(params.get("offset"));
        const rows = Array.from({ length: limit }, (_, index) => createRequestLogEntry({ requestId: `req_${offset + index}` }));
        return HttpResponse.json(createRequestLogsResponse(rows, 120, offset + limit < 120));
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    await user.click(await screen.findByRole("button", { name: "Next page" }));
    await waitFor(() => expect(requestLogCalls(urls).at(-1)?.searchParams.get("offset")).toBe("25"));

    const filter = screen.getByRole("group", { name: "Request status" });
    await user.click(within(filter).getByRole("button", { name: "Errors" }));
    await waitFor(() => {
      const last = requestLogCalls(urls).at(-1);
      expect(last?.searchParams.getAll("status")).toEqual(["error", "rate_limit", "quota", "cancelled"]);
      expect(last?.searchParams.get("offset")).toBe("0");
    });

    await user.click(within(filter).getByRole("button", { name: "Success" }));
    await waitFor(() => expect(requestLogCalls(urls).at(-1)?.searchParams.getAll("status")).toEqual(["ok"]));

    await user.click(within(filter).getByRole("button", { name: "All" }));
    await waitFor(() => expect(requestLogCalls(urls).at(-1)?.searchParams.has("status")).toBe(false));
  });

  it("narrows the account tiles to the selected plan and keeps it in the URL", async () => {
    const user = userEvent.setup({ delay: null });
    server.use(
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(
          createDashboardOverview({
            accounts: [
              createAccountSummary({ accountId: "plus_1", planType: "plus", status: "active" }),
              createAccountSummary({ accountId: "plus_2", planType: "plus", status: "rate_limited" }),
              createAccountSummary({ accountId: "pro_1", planType: "pro", status: "active" }),
            ],
          }),
        ),
      ),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    expect(await screen.findByText("/ 3 active")).toBeInTheDocument();
    await user.click(screen.getByRole("combobox", { name: "Plan" }));
    await user.click(await screen.findByRole("option", { name: "Pro · 1" }));

    expect(await screen.findByText("/ 1 active")).toBeInTheDocument();
    expect(new URLSearchParams(window.location.search).get("plan")).toBe("pro");
  });

  it("shows the free plan's monthly quota on its own and leaves it out of the 5-hour count", async () => {
    server.use(
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(
          createDashboardOverview({
            accounts: [
              createAccountSummary({ accountId: "plus_1", planType: "plus" }),
              createAccountSummary({
                accountId: "free_1",
                planType: "free",
                usage: { primaryRemainingPercent: null, secondaryRemainingPercent: null, monthlyRemainingPercent: 30 },
                windowMinutesPrimary: null,
                windowMinutesSecondary: null,
                windowMinutesMonthly: 43_200,
                resetAtPrimary: null,
                resetAtSecondary: null,
              }),
            ],
          }),
        ),
      ),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    const { unmount } = renderWithProviders(<App />);

    expect(await screen.findByText("Monthly")).toBeInTheDocument();
    expect(screen.getByText("5-hour quota")).toBeInTheDocument();
    expect(screen.queryByText("1/2 accounts with data")).not.toBeInTheDocument();
    unmount();

    window.history.pushState({}, "", "/dashboard/overview?plan=free");
    renderWithProviders(<App />);

    expect(await screen.findByText("Monthly")).toBeInTheDocument();
    expect(screen.queryByText("5-hour quota")).not.toBeInTheDocument();
    expect(screen.queryByText("Weekly")).not.toBeInTheDocument();
    expect(screen.getByText("70%")).toBeInTheDocument();
  });

  it("switches a large plan to distributions instead of one mark per account", async () => {
    const accounts = Array.from({ length: 101 }, (_, index) =>
      createAccountSummary({ accountId: `free_${index}`, planType: "free", email: `f${index}@example.com`, displayName: `f${index}@example.com` }),
    );
    server.use(http.get("/api/dashboard/overview", () => HttpResponse.json(createDashboardOverview({ accounts }))));

    window.history.pushState({}, "", "/dashboard/overview?plan=free");
    renderWithProviders(<App />);

    expect(await screen.findByTestId("status-distribution")).toBeInTheDocument();
    expect(screen.getAllByText("accounts by % used").length).toBeGreaterThan(0);
    expect(screen.queryByText("one column per account")).not.toBeInTheDocument();
  });

  it("stops polling the request list while auto refresh is off", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      useDashboardPreferencesStore.setState({ refreshSeconds: 5 });
      const user = userEvent.setup({ delay: null, advanceTimers: vi.advanceTimersByTime });
      const urls = trackRequests();

      window.history.pushState({}, "", "/dashboard/overview");
      renderWithProviders(<App />);

      await screen.findByRole("switch", { name: "Auto refresh" });
      await waitFor(() => expect(requestLogCalls(urls)).toHaveLength(1));
      await act(() => vi.advanceTimersByTimeAsync(5_500));
      await waitFor(() => expect(requestLogCalls(urls).length).toBeGreaterThanOrEqual(2));

      await user.click(screen.getByRole("switch", { name: "Auto refresh" }));
      const afterToggle = requestLogCalls(urls).length;
      await act(() => vi.advanceTimersByTimeAsync(16_000));
      expect(requestLogCalls(urls)).toHaveLength(afterToggle);
    } finally {
      vi.useRealTimers();
    }
  });

  it("blurs email account labels in privacy mode", async () => {
    usePrivacyStore.setState({ blurred: true });

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const table = await screen.findByRole("table");
    const label = await within(table).findAllByText("primary@example.com");
    expect(label[0]).toHaveClass("privacy-blur");
  });

  it("flags a failed refresh while keeping the last overview on screen", async () => {
    const user = userEvent.setup({ delay: null });

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    expect(await screen.findByRole("heading", { name: "Activity over time" })).toBeInTheDocument();
    server.use(
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json({ error: { code: "boom", message: "overview outage" } }, { status: 500 }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Refresh dashboard" }));

    expect(await screen.findByText("overview outage")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Activity over time" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("keeps activity and requests when the pool has no accounts", async () => {
    server.use(http.get("/api/dashboard/overview", () => HttpResponse.json(createDashboardOverview({ accounts: [] }))));

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    expect(await screen.findByText("No accounts yet")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Activity over time" })).toBeInTheDocument();
    expect(await screen.findByRole("table")).toBeInTheDocument();
  });
  it("shows held stream slots per key, the slot total, live keys outside the list, and partial or unavailable samples", async () => {
    const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
    const row = (apiKeyId: string, streamSlots: number, oldestSlotAcquiredAt: string | null) => ({
      apiKeyId,
      name: `${apiKeyId}-name`,
      requestCount: 3,
      errorCount: 0,
      totalTokens: 100,
      cachedInputTokens: 0,
      lastRequestAt: minutesAgo(1),
      limits: [],
      streamSlots,
      oldestSlotAcquiredAt,
    });
    const rows = [row("busy", 2, minutesAgo(14)), row("idle", 0, null)];
    let streamSlots: {
      status: "ok" | "partial" | "unavailable";
      slotCount: number;
      keyCount: number;
      unlistedKeys: { apiKeyId: string; name: string; streamSlots: number; oldestSlotAcquiredAt: string }[];
    } = {
      status: "ok",
      slotCount: 3,
      keyCount: 2,
      unlistedKeys: [
        { apiKeyId: "hung", name: "hung-name", streamSlots: 1, oldestSlotAcquiredAt: minutesAgo(125) },
      ],
    };
    server.use(
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(
          createDashboardOverview({ apiKeyUsage: { window: "1h", usedKeyCount: rows.length, rows, streamSlots } }),
        ),
      ),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    const { unmount } = renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    const total = await within(keysSection).findByText("3 stream slots");
    expect(total).toHaveAttribute("title", expect.stringContaining("across all keys"));
    const [busy, idle] = within(keysSection).getAllByRole("listitem");
    const badge = within(busy).getByLabelText("2 stream slots held, oldest for 14m");
    expect(badge).toHaveTextContent("2 · 14m");
    expect(badge).toHaveAttribute("title", expect.stringContaining("Model-source traffic is excluded"));
    expect(within(idle).queryByLabelText(/stream slots held/)).not.toBeInTheDocument();

    const unlisted = within(keysSection).getByRole("list", { name: "Holding slots outside the list above" });
    const [hung] = within(unlisted).getAllByRole("listitem");
    expect(hung).toHaveTextContent("hung-name");
    expect(within(hung).getByLabelText("1 stream slot held, oldest for 2h")).toBeInTheDocument();
    unmount();

    streamSlots = { ...streamSlots, status: "partial" };
    const partialRender = renderWithProviders(<App />);
    const partialSection = await screen.findByRole("region", { name: "API keys in use" });
    expect(await within(partialSection).findByText("3 stream slots · partial")).toBeInTheDocument();
    partialRender.unmount();

    streamSlots = { status: "unavailable", slotCount: 0, keyCount: 0, unlistedKeys: [] };
    renderWithProviders(<App />);
    const unavailableSection = await screen.findByRole("region", { name: "API keys in use" });
    expect(await within(unavailableSection).findByText("Stream slots: —")).toBeInTheDocument();
    expect(within(unavailableSection).queryByLabelText(/stream slots held/)).not.toBeInTheDocument();
  });


  it("keeps the stream slot sample state visible next to stale window data", async () => {
    const user = userEvent.setup();
    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        if (new URL(request.url).searchParams.get("apiKeyWindow") === "8h") {
          return HttpResponse.json({ error: { code: "window_failed", message: "8h overview failed" } }, { status: 500 });
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              window: "1h",
              usedKeyCount: 1,
              rows: [
                {
                  apiKeyId: "k_1h",
                  name: "one-hour-working",
                  requestCount: 1,
                  errorCount: 0,
                  totalTokens: 10,
                  cachedInputTokens: 0,
                  streamSlots: 1,
                  oldestSlotAcquiredAt: new Date(Date.now() - 5 * 60_000).toISOString(),
                },
              ],
              streamSlots: { status: "partial", slotCount: 1, keyCount: 1, unlistedKeys: [] },
            },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);
    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    const summary = await within(keysSection).findByText("1 stream slot · partial");
    expect(summary).toHaveAttribute("title", expect.stringContaining("Some replicas did not report"));

    const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
    await user.click(within(windowGroup).getByRole("button", { name: "8h" }));

    const status = await within(keysSection).findByText("Showing 1h data · 8h failed");
    const banner = status.closest("[role=status]") as HTMLElement;
    expect(within(banner).getByText("1 stream slot · partial")).toBeInTheDocument();
    expect(within(keysSection).getByLabelText("1 stream slot held, oldest for 5m")).toBeInTheDocument();
  });

});
