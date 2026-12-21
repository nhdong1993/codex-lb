import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { BrowserRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import type { LimitType, LimitWindowType } from "@/features/api-keys/schemas";
import { installAccessCacheEviction } from "@/features/auth/access-cache-eviction";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import { useDashboardPreferencesStore } from "@/hooks/use-dashboard-preferences";
import { usePrivacyStore } from "@/hooks/use-privacy";
import {
  ADMIN_PERMISSIONS,
  createAccountSummary,
  createDashboardAuthSession,
  createDashboardOverview,
  createDashboardProjections,
  createRequestLogEntry,
  createRequestLogsResponse,
} from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";
import * as dashboardUtils from "@/features/dashboard/utils";

const APP_SHELL_PATHS = new Set([
  "/api/accounts",
  "/api/dashboard-auth/session",
  "/api/runtime/version",
  "/api/settings",
  "/api/settings/telemetry",
  "/health",
  "/health/ready",
]);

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
    const dashboardDataPaths = [...paths].filter((pathname) => !APP_SHELL_PATHS.has(pathname)).sort();
    expect(dashboardDataPaths).toEqual(["/api/dashboard/overview", "/api/request-logs"]);
    expect(paths).not.toContain("/api/api-keys/");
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
    const row = (apiKeyId: string, limits: ReturnType<typeof limit>[]) => ({
      apiKeyId,
      name: `${apiKeyId}-name`,
      requestCount: 1_234,
      errorCount: apiKeyId === "hot" ? 3 : 0,
      totalTokens: 4_640_000,
      cachedInputTokens: 0,
      lastRequestAt: new Date(Date.now() - 5 * 60_000).toISOString(),
      limits,
    });
    const rows = [
      row("hot", [
        limit(1, "total_tokens", "weekly", 40, 100),
        limit(2, "total_tokens", "daily", 95, 100, "gpt-5.1"),
      ]),
      row("tiny", [limit(3, "cost_usd", "daily", 19, 20)]),
      row("open", []),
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
    for (const label of ["Key", "Last used", "Requests", "Tokens", "Errors", "Limit"]) {
      expect(within(header).getByText(label)).toBeInTheDocument();
    }
    const [hot, tiny, open, edge, warm, exact, forever] = within(keysSection).getAllByRole("listitem");
    expect(within(hot).getByText("1.23K")).toBeInTheDocument();
    expect(within(hot).getByText("4.64M")).toBeInTheDocument();
    expect(within(hot).getByText("3")).toBeInTheDocument();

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
    expect(within(open).getByText("—")).toBeInTheDocument();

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
        return undefined;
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

  it("renders compact API key chips with 30m/1h/4h/8h selector, local expand to top 25, and model-source reasoning without adding endpoints", async () => {
    const user = userEvent.setup({ delay: null });
    const urls = trackRequests();

    const makeRows = (count: number, prefix: string) =>
      Array.from({ length: count }, (_, idx) => ({
        apiKeyId: `${prefix}_${String(idx + 1).padStart(2, "0")}`,
        name: `${prefix}-key-${String(idx + 1).padStart(2, "0")}`,
        requestCount: 500 - idx * 10,
        errorCount: idx === 0 ? 5 : 0,
        totalTokens: 100_000 - idx * 1_000,
        cachedInputTokens: idx === 0 ? 12_000 : 0,
      }));

    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow") ?? "1h";
        if (win === "30m") {
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: { window: "30m", usedKeyCount: 2, rows: makeRows(2, "halfh") },
            }),
          );
        }
        if (win === "8h") {
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: { window: "8h", usedKeyCount: 26, rows: makeRows(25, "eight") },
            }),
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: { window: "1h", usedKeyCount: 26, rows: makeRows(25, "hour") },
          }),
        );
      }),
      http.get("/api/request-logs", () =>
        HttpResponse.json(
          createRequestLogsResponse(
            [
              createRequestLogEntry({
                requestId: "req_model_src_1",
                accountId: null,
                source: "model_source",
                model: "deepseek-r1-source",
                reasoningEffort: "high",
                reasoningTokens: 412,
                tokens: 1_840,
                apiKeyId: "hour_01",
                apiKeyName: "hour-key-01",
              }),
            ],
            1,
            false,
          ),
        ),
      ),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    const accountsHeading = screen.getByRole("heading", { name: "Accounts" });
    const requestsHeading = screen.getByRole("heading", { name: "Recent requests" });
    expect(accountsHeading.compareDocumentPosition(keysSection) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(keysSection.compareDocumentPosition(requestsHeading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // Default 1h active, compact chips show first 12 of 25 returned keys
    const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
    expect(within(windowGroup).getByRole("button", { name: "1h" })).toHaveAttribute("aria-pressed", "true");
    expect(within(keysSection).getByText("Showing top 25 of 26 keys")).toBeInTheDocument();
    expect(within(keysSection).getByText("hour-key-01")).toBeInTheDocument();
    const firstChip = within(keysSection).getAllByRole("listitem")[0];
    expect(within(firstChip).getByText("5")).toBeInTheDocument();
    expect(firstChip).toHaveAttribute("title", expect.stringContaining("12K cached"));
    expect(within(keysSection).getByText("Showing 12 of 25")).toBeInTheDocument();
    expect(within(keysSection).queryByText("hour-key-25")).not.toBeInTheDocument();

    // Model-source reasoning row renders simultaneously in Recent requests
    expect(await screen.findByText(/deepseek-r1-source/)).toBeInTheDocument();
    expect(screen.getByText("412 reasoning")).toBeInTheDocument();

    // Local expand/collapse reaches key #25 with ZERO network requests
    const requestsBeforeExpand = urls.length;
    await user.click(within(keysSection).getByRole("button", { name: "Show +13 more" }));
    expect(within(keysSection).getByText("Showing 25 of 25")).toBeInTheDocument();
    expect(within(keysSection).getByText("hour-key-25")).toBeInTheDocument();
    expect(urls.length).toBe(requestsBeforeExpand);

    // Switching apiKeyWindow to 30m writes URL param, refetches overview, and hides expand toggle for 2 keys
    await user.click(within(windowGroup).getByRole("button", { name: "30m" }));
    expect(await screen.findByText("halfh-key-01")).toBeInTheDocument();
    expect(new URLSearchParams(window.location.search).get("apiKeyWindow")).toBe("30m");
    const keys30m = screen.getByRole("region", { name: "API keys in use" });
    expect(within(keys30m).getByText("2 keys")).toBeInTheDocument();
    expect(within(keys30m).queryByRole("button", { name: /Show/i })).not.toBeInTheDocument();

    // Switching to 8h resets expanded back to collapsed (12 of 25)
    const windowGroup30m = within(keys30m).getByRole("group", { name: "API keys activity window" });
    await user.click(within(windowGroup30m).getByRole("button", { name: "8h" }));
    expect(await screen.findByText("eight-key-01")).toBeInTheDocument();
    expect(new URLSearchParams(window.location.search).get("apiKeyWindow")).toBe("8h");
    const keys8h = screen.getByRole("region", { name: "API keys in use" });
    expect(within(keys8h).getByText("Showing 12 of 25")).toBeInTheDocument();

    // Returning to default 1h clears apiKeyWindow from URL
    const windowGroup8h = within(keys8h).getByRole("group", { name: "API keys activity window" });
    await user.click(within(windowGroup8h).getByRole("button", { name: "1h" }));
    expect(await within(keys8h).findByText("hour-key-01")).toBeInTheDocument();
    expect(new URLSearchParams(window.location.search).get("apiKeyWindow")).toBeNull();

    // Strict 2-endpoint invariant
    const dashboardDataPaths = [...new Set(urls.map((u) => u.pathname))]
      .filter((pathname) => !APP_SHELL_PATHS.has(pathname))
      .sort();
    expect(dashboardDataPaths).toEqual(["/api/dashboard/overview", "/api/request-logs"]);
  });

  it("shows compact empty state for zero active keys and hides section for legacy payloads or restricted roles", async () => {
    // 1. Empty state when authorized with 0 active keys
    server.use(
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(createDashboardOverview({ apiKeyUsage: { window: "1h", usedKeyCount: 0, rows: [] } })),
      ),
    );
    window.history.pushState({}, "", "/dashboard/overview");
    const first = renderWithProviders(<App />);
    const section = await screen.findByRole("region", { name: "API keys in use" });
    expect(within(section).getByText("No API keys used in the last 1h")).toBeInTheDocument();
    first.unmount();

    // 2. Legacy backend omitting apiKeyUsage hides the section cleanly
    server.use(
      http.get("/api/dashboard/overview", () => {
        const legacy = { ...createDashboardOverview() };
        delete legacy.apiKeyUsage;
        return HttpResponse.json(legacy);
      }),
    );
    const second = renderWithProviders(<App />);
    expect(await screen.findByRole("heading", { name: "Activity over time" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "API keys in use" })).not.toBeInTheDocument();
    second.unmount();

    // 3. Session with only api_keys:read:own (not :all) hides the section even if payload had data
    server.use(
      http.get("/api/dashboard-auth/session", () =>
        HttpResponse.json(
          createDashboardAuthSession({
            role: "admin",
            permissions: ["read", "accounts:read:all", "dashboard:read:all", "api_keys:read:own"],
          }),
        ),
      ),
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              usedKeyCount: 1,
              rows: [
                {
                  apiKeyId: "k_secret",
                  name: "should-never-render",
                  requestCount: 10,
                  errorCount: 0,
                  totalTokens: 500,
                  cachedInputTokens: 0,
                },
              ],
            },
          }),
        ),
      ),
    );
    renderWithProviders(<App />);
    expect(await screen.findByRole("heading", { name: "Activity over time" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "API keys in use" })).not.toBeInTheDocument();
    expect(screen.queryByText("should-never-render")).not.toBeInTheDocument();
  });

  const buildRunwayPace = (topKeyName: string | null) => ({
    totalFullCredits: 100_000,
    totalActualRemainingCredits: 40_000,
    totalExpectedRemainingCredits: 60_000,
    actualUsedPercent: 60,
    scheduledUsedPercent: 40,
    deltaPercent: 20,
    scheduleGapCredits: 20_000,
    smoothedDeltaPercent: 18,
    smoothedScheduleGapCredits: 18_000,
    paceGapSmoothingMinutes: 30,
    overPlanCredits: 20_000,
    projectedShortfallCredits: 10_000,
    pauseForBreakEvenHours: null,
    paceMultiplier: 1.5,
    throttleToPercent: 65,
    reduceByPercent: 35,
    proAccountEquivalentToCoverOverPlan: null,
    proAccountsToCoverOverPlan: null,
    projectedDepletionHours: 16,
    projectedMinimumRemainingCredits: 0,
    forecastBurnRateCreditsPerHour: 2_500,
    scheduledBurnRateCreditsPerHour: 1_500,
    headroomPercent: 40,
    headroomCredits: 40_000,
    burnRateRecentCreditsPerHour: 2_500,
    depletionEtaHours: 16,
    nextReliefInHours: 12,
    nextReliefCredits: 50_000,
    resetEvents: [],
    runwayStatus: "tight" as const,
    saturatedAccountCount: 0,
    topApiKeys: topKeyName
      ? [
          {
            apiKeyId: `key_${topKeyName}`,
            name: topKeyName,
            requests: 320,
            billableTokens: 800_000,
            cachedTokens: 0,
            dominantModel: "gpt-5.2",
          },
        ]
      : [],
    addProAccounts: null,
    status: "behind" as const,
    accountCount: 2,
    staleAccountCount: 0,
    inactiveAccountCount: 0,
    confidence: "high" as const,
  });

  const adminAUser = {
    id: "u-admin-a",
    username: "admin-a",
    displayName: "Admin A",
    role: { id: "r-admin", slug: "admin", name: "Admin", kind: "preset" as const },
  };
  const adminBUser = {
    id: "u-admin-b",
    username: "admin-b",
    displayName: "Admin B",
    role: { id: "r-admin", slug: "admin", name: "Admin", kind: "preset" as const },
  };
  const sameUserAuditor = {
    id: "u-admin-a",
    username: "admin-a",
    displayName: "Admin A",
    role: { id: "r-auditor", slug: "auditor", name: "Auditor", kind: "custom" as const },
  };
  const AUDITOR_PERMISSIONS = [
    "read",
    "accounts:read:all",
    "dashboard:read:all",
    "api_keys:read:all",
  ];
  const GUEST_PERMISSIONS = ["read", "accounts:read:all", "dashboard:read:all"];

  it.each([
    {
      label: "Overview all(A) -> all(B)",
      route: "/dashboard/overview",
      transition: "all-to-all" as const,
      attributionSource: "overview" as const,
    },
    {
      label: "Overview all(A) -> guest",
      route: "/dashboard/overview",
      transition: "all-to-guest" as const,
      attributionSource: "overview" as const,
    },
    {
      label: "Overview same-user assigned role change (drops accounts:write:all)",
      route: "/dashboard/overview",
      transition: "role-change" as const,
      attributionSource: "overview" as const,
    },
    {
      label: "Dashboard (projections attribution) all(A) -> all(B)",
      route: "/dashboard",
      transition: "all-to-all" as const,
      attributionSource: "projections" as const,
    },
    {
      label: "Dashboard (projections attribution) all(A) -> guest",
      route: "/dashboard",
      transition: "all-to-guest" as const,
      attributionSource: "projections" as const,
    },
    {
      label: "Dashboard (overview-supplied attribution) all(A) -> all(B)",
      route: "/dashboard",
      transition: "all-to-all" as const,
      attributionSource: "overview" as const,
    },
    {
      label: "Dashboard (overview-supplied attribution) all(A) -> guest",
      route: "/dashboard",
      transition: "all-to-guest" as const,
      attributionSource: "overview" as const,
    },
    {
      label: "Dashboard same-user assigned role change (drops accounts:write:all)",
      route: "/dashboard",
      transition: "role-change" as const,
      attributionSource: "projections" as const,
    },
  ])(
    "isolates mounted session with in-flight abort and fresh load: $label",
    async ({ route, transition, attributionSource }) => {
      const oldAccountLabel = "private-owner-a@example.com";
      const nextAccountLabel =
        transition === "all-to-all"
          ? "admin-b-account@example.com"
          : transition === "role-change"
            ? "Redacted Account #1"
            : "Guest Loaded Account";
      const oldKeyMarker =
        route === "/dashboard/overview"
          ? "admin-a-overview-key"
          : attributionSource === "projections"
            ? "proj-a-burn-key"
            : "overview-a-burn-key";
      const nextKeyMarker =
        transition === "all-to-guest"
          ? null
          : route === "/dashboard/overview"
            ? transition === "all-to-all"
              ? "admin-b-overview-key"
              : "auditor-overview-key"
            : attributionSource === "projections"
              ? transition === "all-to-all"
                ? "proj-b-burn-key"
                : "proj-auditor-burn-key"
              : "overview-b-burn-key";

      const makeOverviewPayload = (accountLabel: string, keyName: string | null, overviewPaceKey: string | null) =>
        createDashboardOverview({
          accounts: [
            createAccountSummary({
              accountId: "acc_shared",
              chatgptAccountId: "chatgpt_acc_shared",
              displayName: accountLabel,
              email: accountLabel,
            }),
          ],
          weeklyCreditPace:
            route === "/dashboard" && attributionSource === "overview"
              ? buildRunwayPace(overviewPaceKey)
              : null,
          apiKeyUsage: keyName
            ? {
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: `id_${keyName}`,
                    name: keyName,
                    requestCount: 42,
                    errorCount: 1,
                    totalTokens: 12_000,
                    cachedInputTokens: 0,
                  },
                ],
              }
            : null,
        });

      const oldOverview = makeOverviewPayload(
        oldAccountLabel,
        "admin-a-overview-key",
        attributionSource === "overview" ? "overview-a-burn-key" : null,
      );
      const nextOverview = makeOverviewPayload(
        nextAccountLabel,
        nextKeyMarker,
        transition === "all-to-guest"
          ? null
          : attributionSource === "overview"
            ? nextKeyMarker
            : null,
      );
      const oldProjections = createDashboardProjections({
        weeklyCreditPace:
          attributionSource === "projections"
            ? buildRunwayPace("proj-a-burn-key")
            : buildRunwayPace("proj-shadowed-a-key"),
      });
      const nextProjections = createDashboardProjections({
        weeklyCreditPace:
          attributionSource === "projections"
            ? buildRunwayPace(nextKeyMarker)
            : buildRunwayPace("proj-shadowed-next-key"),
      });

      let phase: "initial" | "delayed" | "next" = "initial";
      let delayedSignal: AbortSignal | undefined;
      let releaseDelayed: (() => void) | null = null;
      const delayTarget =
        route === "/dashboard" && attributionSource === "projections" ? "projections" : "overview";

      act(() => {
        useAuthStore.setState({
          initialized: false,
          authenticated: false,
          role: "guest",
          user: null,
          permissions: [],
          canWrite: false,
        });
      });

      server.use(
        http.get("/api/dashboard-auth/session", () =>
          HttpResponse.json(
            createDashboardAuthSession({
              role: "admin",
              permissions: ADMIN_PERMISSIONS,
              user: adminAUser,
            }),
          ),
        ),
        http.get("/api/request-logs", () =>
          HttpResponse.json(
            createRequestLogsResponse(
              [
                createRequestLogEntry({
                  requestId: "req_shared_session",
                  accountId: "acc_shared",
                }),
              ],
              1,
              false,
            ),
          ),
        ),
        http.get("/api/dashboard/overview", async ({ request }) => {
          const url = new URL(request.url);
          const isLiteOverview = url.searchParams.get("weeklyPace") === "false";
          const matchesDelayTarget =
            delayTarget === "overview" && (route === "/dashboard/overview" ? isLiteOverview : !isLiteOverview);
          if (phase === "delayed" && matchesDelayTarget) {
            expect(delayedSignal).toBeUndefined();
            delayedSignal = request.signal;
            await new Promise<void>((resolve) => {
              releaseDelayed = resolve;
            });
            return HttpResponse.json(oldOverview);
          }
          return HttpResponse.json(phase === "next" ? nextOverview : oldOverview);
        }),
        http.get("/api/dashboard/projections", async ({ request }) => {
          if (phase === "delayed" && delayTarget === "projections") {
            expect(delayedSignal).toBeUndefined();
            delayedSignal = request.signal;
            await new Promise<void>((resolve) => {
              releaseDelayed = resolve;
            });
            return HttpResponse.json(oldProjections);
          }
          return HttpResponse.json(phase === "next" ? nextProjections : oldProjections);
        }),
      );

      window.history.pushState({}, "", route);
      const rendered = renderWithProviders(<App />);
      const unsubscribe = installAccessCacheEviction(rendered.queryClient);

      try {
        expect(await screen.findByText(oldKeyMarker)).toBeInTheDocument();
        await waitFor(() => expect(screen.getAllByText(oldAccountLabel).length).toBeGreaterThan(0));

        // Start a delayed refetch for the initial session on the active attribution endpoint
        phase = "delayed";
        void rendered.queryClient.invalidateQueries({
          queryKey: delayTarget === "projections" ? ["dashboard", "projections"] : ["dashboard", "overview"],
        });
        await waitFor(() => expect(releaseDelayed).not.toBeNull());

        // Perform the session transition while the old request is still in flight
        phase = "next";
        act(() => {
          if (transition === "all-to-all") {
            useAuthStore.setState({ user: adminBUser });
          } else if (transition === "role-change") {
            useAuthStore.setState({
              role: "admin",
              user: sameUserAuditor,
              permissions: AUDITOR_PERMISSIONS,
              canWrite: false,
            });
          } else {
            useAuthStore.setState({
              role: "guest",
              user: null,
              permissions: GUEST_PERMISSIONS,
              canWrite: false,
            });
          }
        });

        // Old request MUST abort immediately and old data MUST vanish immediately from DOM and cache
        expect(delayedSignal?.aborted).toBe(true);
        expect(screen.queryByText(oldKeyMarker)).not.toBeInTheDocument();
        expect(screen.queryByText(oldAccountLabel)).not.toBeInTheDocument();

        // Release the delayed old response late: it MUST NOT repopulate old data
        act(() => {
          releaseDelayed?.();
        });

        // Wait for distinct markers proving the NEW session actually loaded
        await waitFor(() => expect(screen.getAllByText(nextAccountLabel).length).toBeGreaterThan(0));
        expect(screen.queryByText(oldKeyMarker)).not.toBeInTheDocument();
        expect(screen.queryByText(oldAccountLabel)).not.toBeInTheDocument();
        const cachedPayloadText = JSON.stringify(
          rendered.queryClient
            .getQueryCache()
            .findAll({ queryKey: ["dashboard"] })
            .map((entry) => entry.state.data),
        );
        expect(cachedPayloadText).not.toContain(oldAccountLabel);
        expect(cachedPayloadText).not.toContain(oldKeyMarker);

        if (nextKeyMarker) {
          expect(await screen.findByText(nextKeyMarker)).toBeInTheDocument();
          if (route === "/dashboard" && attributionSource === "overview") {
            // Confirm attribution came from Overview rather than Projections
            expect(screen.queryByText("proj-shadowed-next-key")).not.toBeInTheDocument();
          }
        } else if (route === "/dashboard/overview") {
          expect(screen.queryByRole("region", { name: "API keys in use" })).not.toBeInTheDocument();
        } else {
          expect(screen.queryByTestId("runway-attribution")).not.toBeInTheDocument();
        }
      } finally {
        unsubscribe();
        rendered.unmount();
      }
    },
  );

  it("isolates Recent requests key identity and open details dialog across admin-to-guest transitions when replacement logs are delayed", async () => {
    const user = userEvent.setup();
    const adminUser = {
      id: "u-log-admin",
      username: "admin",
      displayName: null,
      role: { id: "role-admin", slug: "admin", name: "Admin", kind: "preset" },
    };
    const logAdminPermissions = [...ADMIN_PERMISSIONS, "conversations:read:all"];
    act(() => {
      useAuthStore.setState({
        initialized: false,
        authenticated: false,
        role: "guest",
        user: null,
        permissions: [],
        canWrite: false,
      });
    });

    let phase: "admin" | "delayed-admin" | "guest" = "admin";
    let delayedLogSignal: AbortSignal | undefined;
    let releaseDelayedAdminLog: (() => void) | null = null;
    let releaseGuestLog: (() => void) | null = null;

    server.use(
      http.get("/api/dashboard-auth/session", () =>
        HttpResponse.json(
          createDashboardAuthSession({
            role: "admin",
            permissions: logAdminPermissions,
            user: adminUser,
          }),
        ),
      ),
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(createDashboardOverview({ apiKeyUsage: null })),
      ),
      http.get("/api/request-logs", async ({ request }) => {
        if (phase === "delayed-admin") {
          delayedLogSignal = request.signal;
          await new Promise<void>((resolve) => {
            releaseDelayedAdminLog = resolve;
          });
          return HttpResponse.json(
            createRequestLogsResponse(
              [
                createRequestLogEntry({
                  requestId: "req_admin_secret_late",
                  apiKeyName: "secret-log-only-key",
                  model: "gpt-5.2-codex",
                }),
              ],
              1,
              false,
            ),
          );
        }
        if (phase === "guest") {
          await new Promise<void>((resolve) => {
            releaseGuestLog = resolve;
          });
          return HttpResponse.json(
            createRequestLogsResponse(
              [
                createRequestLogEntry({
                  requestId: "req_guest_redacted",
                  apiKeyId: null,
                  apiKeyName: null,
                  model: "guest-redacted-model",
                }),
              ],
              1,
              false,
            ),
          );
        }
        return HttpResponse.json(
          createRequestLogsResponse(
            [
              createRequestLogEntry({
                requestId: "req_admin_secret",
                apiKeyId: "key_secret",
                apiKeyName: "secret-log-only-key",
                clientIp: "10.99.88.77",
                model: "gpt-5.2-codex",
              }),
            ],
            1,
            false,
          ),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    const rendered = renderWithProviders(<App />);
    const unsubscribe = installAccessCacheEviction(rendered.queryClient);

    try {
      expect(await screen.findByText("secret-log-only-key")).toBeInTheDocument();

      // Open Request Details dialog so component state holds selectedRequest
      await user.click(screen.getByRole("button", { name: "View Details" }));
      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).getByText("req_admin_secret")).toBeInTheDocument();
      expect(within(dialog).getByText("10.99.88.77")).toBeInTheDocument();

      // Kick off an in-flight admin log refetch so we verify AbortSignal cancellation too
      phase = "delayed-admin";
      void rendered.queryClient.invalidateQueries({ queryKey: ["dashboard", "overview-requests"] });
      await waitFor(() => expect(releaseDelayedAdminLog).not.toBeNull());

      // Downgrade to guest while guest logs are still pending
      phase = "guest";
      act(() => {
        useAuthStore.setState({
          role: "guest",
          user: null,
          permissions: GUEST_PERMISSIONS,
          canWrite: false,
        });
      });

      await waitFor(() => expect(releaseGuestLog).not.toBeNull());
      expect(delayedLogSignal?.aborted).toBe(true);
      // Private log-only key & dialog details MUST vanish immediately before guest response arrives
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(screen.queryByText("secret-log-only-key")).not.toBeInTheDocument();
      expect(screen.queryByText("10.99.88.77")).not.toBeInTheDocument();

      // Late admin response settling MUST NOT repopulate
      act(() => {
        releaseDelayedAdminLog?.();
      });
      expect(screen.queryByText("secret-log-only-key")).not.toBeInTheDocument();

      // Release guest redacted response and verify it renders cleanly
      act(() => {
        releaseGuestLog?.();
      });
      expect(await screen.findByText(/guest-redacted-model/)).toBeInTheDocument();
      expect(screen.queryByText("secret-log-only-key")).not.toBeInTheDocument();
    } finally {
      unsubscribe();
      rendered.unmount();
    }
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

  it("labels nonempty placeholder statistics with the displayed window while switching windows", async () => {
    const user = userEvent.setup();
    let release30m: (() => void) | null = null;
    const rows8h = Array.from({ length: 25 }, (_, i) => ({
      apiKeyId: `k8_${i}`,
      name: `eight-key-${String(i + 1).padStart(2, "0")}`,
      requestCount: 100 - i,
      errorCount: 0,
      totalTokens: 10_000,
      cachedInputTokens: 0,
    }));

    server.use(
      http.get("/api/dashboard/overview", async ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        if (win === "30m") {
          await new Promise<void>((resolve) => {
            release30m = resolve;
          });
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: {
                window: "30m",
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: "k30_1",
                    name: "fresh-30m-key",
                    requestCount: 5,
                    errorCount: 0,
                    totalTokens: 500,
                    cachedInputTokens: 0,
                  },
                ],
              },
            }),
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: { window: "8h", usedKeyCount: 26, rows: rows8h },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview?apiKeyWindow=8h");
    renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    expect(within(keysSection).getByText("eight-key-01")).toBeInTheDocument();

    const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
    const btn30m = within(windowGroup).getByRole("button", { name: "30m" });
    await user.click(btn30m);
    await waitFor(() => expect(release30m).not.toBeNull());

    // Selector remains mounted & focused, and the busy card explicitly labels the 8h placeholder counts/chips
    expect(btn30m).toHaveAttribute("aria-pressed", "true");
    const busyCard = keysSection.querySelector('[aria-busy="true"]');
    expect(busyCard).not.toBeNull();
    expect(within(busyCard as HTMLElement).getByText("Showing 8h data · loading 30m…")).toBeInTheDocument();
    expect(within(busyCard as HTMLElement).getByText("Showing top 25 of 26 keys")).toBeInTheDocument();
    // Unqualified count must NOT appear outside the busy card during transition
    expect(within(keysSection).getAllByText("Showing top 25 of 26 keys")).toHaveLength(1);

    act(() => {
      release30m?.();
    });
    expect(await within(keysSection).findByText("fresh-30m-key")).toBeInTheDocument();
    expect(within(keysSection).queryByText("Showing 8h data · loading 30m…")).not.toBeInTheDocument();
    expect(within(keysSection).getByText("1 key")).toBeInTheDocument();
  });

  it("resets expansion on browser Back/Forward without extra fetches and renders full zero and <0.1% hover tooltip details", async () => {
    const user = userEvent.setup();
    let overviewFetches = 0;
    const rows8h = Array.from({ length: 25 }, (_, i) => ({
      apiKeyId: `hist_8h_${i}`,
      name: i === 0 ? "healthy-zero-key" : i === 1 ? "tiny-err-key" : `hist-key-${String(i + 1).padStart(2, "0")}`,
      requestCount: 5_000 - i * 10,
      errorCount: i === 1 ? 1 : 0,
      totalTokens: 10_000,
      cachedInputTokens: 0,
    }));
    const rows1h = Array.from({ length: 15 }, (_, i) => ({
      apiKeyId: `hist_1h_${i}`,
      name: `oneh-key-${String(i + 1).padStart(2, "0")}`,
      requestCount: 500 - i,
      errorCount: 0,
      totalTokens: 5_000,
      cachedInputTokens: 100,
    }));

    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        overviewFetches += 1;
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage:
              win === "8h"
                ? { window: "8h", usedKeyCount: 25, rows: rows8h }
                : { window: "1h", usedKeyCount: 15, rows: rows1h },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview?apiKeyWindow=1h");
    const prodClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false, staleTime: 30_000, gcTime: 300_000 },
      },
    });
    const rendered = render(
      <QueryClientProvider client={prodClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>,
    );

    try {
      const keysSection = await screen.findByRole("region", { name: "API keys in use" });
      expect(within(keysSection).getByText("oneh-key-01")).toBeInTheDocument();

      // Navigate to 8h (pushes history entry) and expand to 25 chips
      const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
      await user.click(within(windowGroup).getByRole("button", { name: "8h" }));
      expect(await within(keysSection).findByText("healthy-zero-key")).toBeInTheDocument();

      // Verify full hover tooltip details: measured zeros + <0.1% small positive error rate (never 0.0%)
      const chips = within(keysSection).getAllByRole("listitem");
      expect(chips[0]).toHaveAttribute("title", "healthy-zero-key — 5K req · 10K tok · 0 cached · 0 err (0.0%)");
      expect(within(chips[0]).queryByText(/err/)).not.toBeInTheDocument();
      expect(chips[1]).toHaveAttribute("title", "tiny-err-key — 4.99K req · 10K tok · 0 cached · 1 err (<0.1%)");
      expect(within(chips[1]).getByText("1")).toBeInTheDocument();

      const fetchesAfter8h = overviewFetches;
      await user.click(within(keysSection).getByRole("button", { name: "Show +13 more" }));
      expect(within(keysSection).getAllByRole("listitem")).toHaveLength(25);
      expect(overviewFetches).toBe(fetchesAfter8h);

      // Browser Back to 1h -> 12 chips, then Browser Forward to 8h -> MUST reset back to 12 chips with zero extra fetches
      act(() => {
        window.history.back();
      });
      expect(await within(keysSection).findByText("oneh-key-01")).toBeInTheDocument();
      expect(within(keysSection).getAllByRole("listitem")).toHaveLength(12);
      expect(overviewFetches).toBe(fetchesAfter8h);

      act(() => {
        window.history.forward();
      });
      expect(await within(keysSection).findByText("healthy-zero-key")).toBeInTheDocument();
      expect(within(keysSection).getAllByRole("listitem")).toHaveLength(12);
      expect(within(keysSection).getByText("Showing 12 of 25")).toBeInTheDocument();
      expect(overviewFetches).toBe(fetchesAfter8h);
    } finally {
      rendered.unmount();
      prodClient.clear();
    }
  });

  it("labels windowless summaries as previous data during both pending and failed window transitions", async () => {
    const user = userEvent.setup();
    let release30m: (() => void) | null = null;
    const windowlessSummary = {
      usedKeyCount: 2,
      rows: [
        {
          apiKeyId: "k_legacy_1",
          name: "legacy-windowless-key",
          requestCount: 90,
          errorCount: 0,
          totalTokens: 15_000,
          cachedInputTokens: 0,
        },
        {
          apiKeyId: "k_legacy_2",
          name: "legacy-windowless-2",
          requestCount: 10,
          errorCount: 0,
          totalTokens: 2_000,
          cachedInputTokens: 0,
        },
      ],
    };

    server.use(
      http.get("/api/dashboard/overview", async ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        if (win === "30m") {
          await new Promise<void>((resolve) => {
            release30m = resolve;
          });
          return HttpResponse.json(
            { error: { code: "window_failed", message: "30m temporarily unavailable" } },
            { status: 500 },
          );
        }
        return HttpResponse.json(createDashboardOverview({ apiKeyUsage: windowlessSummary }));
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    renderWithProviders(<App />);

    const keysSection = await screen.findByRole("region", { name: "API keys in use" });
    expect(within(keysSection).getByText("legacy-windowless-key")).toBeInTheDocument();
    expect(within(keysSection).getByText("2 keys")).toBeInTheDocument();

    // Pending transition on a windowless summary MUST NOT infer "30m"; it labels previous data inside the busy card
    const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
    await user.click(within(windowGroup).getByRole("button", { name: "30m" }));
    await waitFor(() => expect(release30m).not.toBeNull());

    const busyCard = keysSection.querySelector('[aria-busy="true"]');
    expect(busyCard).not.toBeNull();
    expect(within(busyCard as HTMLElement).getByText("Showing previous data · loading 30m…")).toBeInTheDocument();
    expect(within(busyCard as HTMLElement).getByText("2 keys")).toBeInTheDocument();
    expect(within(keysSection).getAllByText("2 keys")).toHaveLength(1);

    // Failed transition (500) on a windowless summary MUST STILL label previous data as stale, not 30m
    act(() => {
      release30m?.();
    });
    expect(await screen.findByText("30m temporarily unavailable")).toBeInTheDocument();
    expect(within(keysSection).getByText("Showing previous data · 30m failed")).toBeInTheDocument();
    expect(within(keysSection).getAllByText("2 keys")).toHaveLength(1);
    expect(within(windowGroup).getByRole("button", { name: "1h" })).toBeInTheDocument();
  });

  it("hides protected overview data across production retries and Back navigation before delayed session refresh completes, without letting stale refreshes overwrite logout", async () => {
    const user = userEvent.setup();
    let overview8hAttempts = 0;
    let sessionCallCount = 0;
    let releaseDenialRefresh: (() => void) | null = null;
    let releaseBack1h: (() => void) | null = null;
    let back1hPending = false;
    const adminUser = {
      id: "u-revoke",
      username: "revoked-admin",
      displayName: null,
      role: { id: "role-admin", slug: "admin", name: "Admin", kind: "preset" },
    };

    act(() => {
      useAuthStore.setState({
        initialized: false,
        authenticated: false,
        role: "guest",
        user: null,
        permissions: [],
        canWrite: false,
      });
    });

    server.use(
      http.get("/api/dashboard-auth/session", async () => {
        sessionCallCount += 1;
        if (sessionCallCount === 1) {
          // Initial admin boot
          return HttpResponse.json(
            createDashboardAuthSession({
              role: "admin",
              permissions: ADMIN_PERMISSIONS,
              user: adminUser,
            }),
          );
        }
        if (sessionCallCount === 2) {
          // Denial-triggered refresh: held open while Back navigation AND logout+guest refresh complete!
          await new Promise<void>((resolve) => {
            releaseDenialRefresh = resolve;
          });
          // Even if the stale earlier refresh resolves late with the old admin identity, it MUST be ignored
          return HttpResponse.json(
            createDashboardAuthSession({
              role: "admin",
              permissions: ADMIN_PERMISSIONS,
              user: adminUser,
            }),
          );
        }
        // Post-logout guest session completes BEFORE the stale denial refresh resolves
        return HttpResponse.json(
          createDashboardAuthSession({
            role: "guest",
            permissions: GUEST_PERMISSIONS,
            user: null,
          }),
        );
      }),
      http.post("/api/dashboard-auth/logout", () => HttpResponse.json({ status: "ok" })),
      http.get("/api/dashboard/overview", async ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        if (win === "8h") {
          overview8hAttempts += 1;
          if (overview8hAttempts === 1) {
            return HttpResponse.json(
              {
                error: {
                  code: "permission_required",
                  message: "Permission accounts:read required",
                },
              },
              { status: 403 },
            );
          }
          // If retry: 1 mistakenly retried a 403, returning 503 here would unmask that bug
          return HttpResponse.json(
            { error: { code: "upstream_down", message: "Service unavailable" } },
            { status: 503 },
          );
        }
        if (back1hPending) {
          if (releaseBack1h === null) {
            await new Promise<void>((resolve) => {
              releaseBack1h = resolve;
            });
          }
          return HttpResponse.json(
            { error: { code: "upstream_down", message: "1h transient 503 after denial" } },
            { status: 503 },
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              window: "1h",
              usedKeyCount: 1,
              rows: [
                {
                  apiKeyId: "k_auth_1h",
                  name: "authorized-only-key",
                  requestCount: 20,
                  errorCount: 0,
                  totalTokens: 5_000,
                  cachedInputTokens: 0,
                },
              ],
            },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview");
    // Match production QueryClient (`retry: 1`, `staleTime: 30_000`) to prove 403 is never retried and Back cannot reuse placeholder/cache
    const prodClient = new QueryClient({
      defaultOptions: {
        queries: { retry: 1, retryDelay: 0, staleTime: 30_000, gcTime: 300_000 },
      },
    });
    const rendered = render(
      <QueryClientProvider client={prodClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>,
    );
    const unsubscribe = installAccessCacheEviction(prodClient);

    try {
      const keysSection = await screen.findByRole("region", { name: "API keys in use" });
      expect(within(keysSection).getByText("authorized-only-key")).toBeInTheDocument();

      // Spy on refreshSession so we capture and await the exact denial-triggered promise (ISSUE-10)
      const originalRefreshSession = useAuthStore.getState().refreshSession;
      let denialRefreshPromise: Promise<Awaited<ReturnType<typeof originalRefreshSession>>> | null = null;
      const refreshSpy = vi.fn(() => {
        const promise = originalRefreshSession();
        if (denialRefreshPromise === null) {
          denialRefreshPromise = promise;
        }
        return promise;
      });
      useAuthStore.setState({ refreshSession: refreshSpy });

      try {
        // Switch to 8h returning 403 permission_required with production retry: 1
        back1hPending = true;
        const windowGroup = within(keysSection).getByRole("group", { name: "API keys activity window" });
        await user.click(within(windowGroup).getByRole("button", { name: "8h" }));

        expect(await screen.findByText("Permission accounts:read required")).toBeInTheDocument();
        // Typed auth denial MUST NOT be retried (attempts === 1, never reached the 503 fallback)
        expect(overview8hAttempts).toBe(1);
        expect(screen.queryByRole("region", { name: "API keys in use" })).not.toBeInTheDocument();
        expect(screen.queryByText("authorized-only-key")).not.toBeInTheDocument();
        expect(screen.queryByRole("heading", { name: "Accounts" })).not.toBeInTheDocument();

        // Wait until the denial-triggered refreshSession() is in flight (still NOT settled!)
        await waitFor(() => expect(releaseDenialRefresh).not.toBeNull());
        expect(denialRefreshPromise).not.toBeNull();

        // Navigate Back to 1h BEFORE session refresh completes (same accessScopeKey!):
        // observer placeholderData AND stale invalidation MUST NOT restore authorized-only-key!
        act(() => {
          window.history.back();
        });
        await waitFor(() => expect(releaseBack1h).not.toBeNull());
        expect(screen.queryByText("authorized-only-key")).not.toBeInTheDocument();
        expect(screen.queryByRole("region", { name: "API keys in use" })).not.toBeInTheDocument();

        // Even if 1h subsequently returns 503 while scope is denied, the denial stays authoritative and protected data stays suppressed
        act(() => {
          releaseBack1h?.();
        });
        await waitFor(() =>
          expect(
            prodClient
              .getQueryCache()
              .findAll({ queryKey: ["dashboard", "overview"] })
              .some((query) => query.state.error?.message === "1h transient 503 after denial"),
          ).toBe(true),
        );
        expect(screen.getByText("Permission accounts:read required")).toBeInTheDocument();
        expect(screen.queryByText("authorized-only-key")).not.toBeInTheDocument();

        // ISSUE-8: While denial-triggered refresh is STILL open, complete logout + guest refresh
        await act(async () => {
          await useAuthStore.getState().logout();
        });
        expect(useAuthStore.getState().role).toBe("guest");
        expect(useAuthStore.getState().user).toBeNull();

        // Release and explicitly await the exact stale denial-triggered refresh promise (ISSUE-10)
        const staleSession = await act(async () => {
          releaseDenialRefresh?.();
          return denialRefreshPromise!;
        });
        expect(staleSession.role).toBe("admin");
        expect(useAuthStore.getState().role).toBe("guest");
        expect(useAuthStore.getState().user).toBeNull();
        expect(useAuthStore.getState().permissions).toEqual(GUEST_PERMISSIONS);
        expect(screen.queryByText("authorized-only-key")).not.toBeInTheDocument();
      } finally {
        useAuthStore.setState({ refreshSession: originalRefreshSession });
      }
    } finally {
      unsubscribe();
      rendered.unmount();
      prodClient.clear();
    }
  });

  it("hides visible 8h Overview on sibling StatusBar 403, rejects pre-denial in-flight 8h success, and restores on post-denial retry including subsequent uncached window switches", async () => {
    const user = userEvent.setup();
    let overview8hPhase: "initial" | "pre-denial-inflight" | "post-denial-restored" = "initial";
    let releasePreDenial8h: (() => void) | null = null;
    let releaseUncached4h: (() => void) | null = null;
    let denyStatusBar1h = false;
    let sessionRefreshes = 0;
    const adminUser = {
      id: "u-sibling-denial",
      username: "admin",
      displayName: null,
      role: { id: "role-admin", slug: "admin", name: "Admin", kind: "preset" },
    };

    act(() => {
      useAuthStore.setState({
        initialized: false,
        authenticated: false,
        role: "guest",
        user: null,
        permissions: [],
        canWrite: false,
      });
    });

    server.use(
      http.get("/api/dashboard-auth/session", () => {
        sessionRefreshes += 1;
        return HttpResponse.json(
          createDashboardAuthSession({
            role: "admin",
            permissions: ADMIN_PERMISSIONS,
            user: adminUser,
          }),
        );
      }),
      http.get("/api/dashboard/overview", async ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        if (win === "4h") {
          await new Promise<void>((resolve) => {
            releaseUncached4h = resolve;
          });
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: {
                window: "4h",
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: "k_4h_fresh",
                    name: "fresh-4h-after-recovery",
                    requestCount: 18,
                    errorCount: 0,
                    totalTokens: 5_200,
                    cachedInputTokens: 0,
                  },
                ],
              },
            }),
          );
        }
        if (win === "8h") {
          if (overview8hPhase === "pre-denial-inflight") {
            await new Promise<void>((resolve) => {
              releasePreDenial8h = resolve;
            });
            return HttpResponse.json(
              createDashboardOverview({
                apiKeyUsage: {
                  window: "8h",
                  usedKeyCount: 1,
                  rows: [
                    {
                      apiKeyId: "k_8h_stale",
                      name: "pre-denial-stale-8h-key",
                      requestCount: 16,
                      errorCount: 0,
                      totalTokens: 4_500,
                      cachedInputTokens: 0,
                    },
                  ],
                },
              }),
            );
          }
          if (overview8hPhase === "post-denial-restored") {
            return HttpResponse.json(
              createDashboardOverview({
                apiKeyUsage: {
                  window: "8h",
                  usedKeyCount: 1,
                  rows: [
                    {
                      apiKeyId: "k_8h_restored",
                      name: "post-denial-restored-8h-key",
                      requestCount: 22,
                      errorCount: 0,
                      totalTokens: 6_000,
                      cachedInputTokens: 0,
                    },
                  ],
                },
              }),
            );
          }
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: {
                window: "8h",
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: "k_8h_visible",
                    name: "eight-hour-secret-key",
                    requestCount: 15,
                    errorCount: 0,
                    totalTokens: 4_000,
                    cachedInputTokens: 0,
                  },
                ],
              },
            }),
          );
        }
        // Default 1h query owned by StatusBar
        if (denyStatusBar1h) {
          return HttpResponse.json(
            { error: { code: "permission_required", message: "Permission accounts:read required" } },
            { status: 403 },
          );
        }
        return HttpResponse.json(createDashboardOverview({ apiKeyUsage: { window: "1h", usedKeyCount: 0, rows: [] } }));
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview?apiKeyWindow=8h");
    const prodClient = new QueryClient({
      defaultOptions: {
        queries: { retry: 1, retryDelay: 0, staleTime: 30_000, gcTime: 300_000 },
      },
    });
    const rendered = render(
      <QueryClientProvider client={prodClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>,
    );
    const unsubscribe = installAccessCacheEviction(prodClient);

    try {
      const keysSection = await screen.findByRole("region", { name: "API keys in use" });
      expect(within(keysSection).getByText("eight-hour-secret-key")).toBeInTheDocument();
      const refreshesBeforeDenial = sessionRefreshes;

      // 1. Start an 8h poll BEFORE the denial occurs (held in flight)
      overview8hPhase = "pre-denial-inflight";
      const overview8hQueries = prodClient
        .getQueryCache()
        .findAll({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"] })
        .filter((query) => query.queryKey.length === 6 && query.queryKey[5] === "8h");
      expect(overview8hQueries).toHaveLength(1);
      const preDenial8hFetch = overview8hQueries[0]!.fetch().catch(() => undefined);
      await waitFor(() => expect(releasePreDenial8h).not.toBeNull());

      // 2. While 8h is in flight, StatusBar's 1h poll receives 403
      denyStatusBar1h = true;
      const statusBar1hQueries = prodClient
        .getQueryCache()
        .findAll({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"] })
        .filter((query) => query.queryKey.length === 5);
      expect(statusBar1hQueries).toHaveLength(1);
      await act(async () => {
        await statusBar1hQueries[0]?.fetch().catch(() => undefined);
      });

      // Visible 8h Overview hides immediately
      expect(await screen.findByText("Permission accounts:read required")).toBeInTheDocument();
      expect(screen.queryByText("eight-hour-secret-key")).not.toBeInTheDocument();
      expect(screen.queryByRole("region", { name: "API keys in use" })).not.toBeInTheDocument();
      await waitFor(() => expect(sessionRefreshes).toBe(refreshesBeforeDenial + 1));

      // 3. Earlier pre-denial 8h poll resolves 200 late -> MUST NOT clear denial or render pre-denial data
      await act(async () => {
        releasePreDenial8h?.();
        await preDenial8hFetch;
      });
      expect(screen.queryByText("pre-denial-stale-8h-key")).not.toBeInTheDocument();
      expect(screen.queryByText("eight-hour-secret-key")).not.toBeInTheDocument();
      expect(screen.getByText("Permission accounts:read required")).toBeInTheDocument();

      // 3b. ISSUE-14: ONLY StatusBar 1h recovers with 200 (apiKeyUsage: null); un-refreshed gen-0 8h MUST stay hidden!
      denyStatusBar1h = false;
      await act(async () => {
        await statusBar1hQueries[0]?.fetch();
      });
      expect(screen.queryByText("eight-hour-secret-key")).not.toBeInTheDocument();
      expect(screen.queryByText("pre-denial-stale-8h-key")).not.toBeInTheDocument();
      expect(screen.queryByRole("region", { name: "API keys in use" })).not.toBeInTheDocument();
      expect(screen.getByText("Permission accounts:read required")).toBeInTheDocument();

      // 4. Post-denial retry starts fresh (new generation) and succeeds -> restores the page cleanly
      overview8hPhase = "post-denial-restored";
      await user.click(screen.getByRole("button", { name: "Retry" }));
      const restoredSection = await screen.findByRole("region", { name: "API keys in use" });
      expect(within(restoredSection).getByText("post-denial-restored-8h-key")).toBeInTheDocument();

      // 5. ISSUE-17: Switching to an uncached 4h window after recovery must keep the authorized 8h
      // placeholder & selector mounted while 4h loads — never flashing the old 403 permission error.
      const windowGroup = within(restoredSection).getByRole("group", { name: "API keys activity window" });
      const btn4h = within(windowGroup).getByRole("button", { name: "4h" });
      await user.click(btn4h);
      await waitFor(() => expect(releaseUncached4h).not.toBeNull());

      expect(screen.queryByText("Permission accounts:read required")).not.toBeInTheDocument();
      expect(btn4h).toHaveAttribute("aria-pressed", "true");
      expect(within(restoredSection).getByText("Showing 8h data · loading 4h…")).toBeInTheDocument();
      expect(within(restoredSection).getByText("post-denial-restored-8h-key")).toBeInTheDocument();

      act(() => {
        releaseUncached4h?.();
      });
      expect(await within(restoredSection).findByText("fresh-4h-after-recovery")).toBeInTheDocument();
      expect(within(restoredSection).queryByText("Showing 8h data · loading 4h…")).not.toBeInTheDocument();
    } finally {
      unsubscribe();
      rendered.unmount();
      prodClient.clear();
    }
  });

  it("hides cached Overview and Projections on /dashboard when sibling StatusBar receives 403 while preserving 5xx stale data", async () => {
    let denyStatusBar = false;
    let failFull500 = false;
    const adminUser = {
      id: "u-full-dashboard-denial",
      username: "admin",
      displayName: null,
      role: { id: "role-admin", slug: "admin", name: "Admin", kind: "preset" },
    };

    act(() => {
      useAuthStore.setState({
        initialized: false,
        authenticated: false,
        role: "guest",
        user: null,
        permissions: [],
        canWrite: false,
      });
    });

    server.use(
      http.get("/api/dashboard-auth/session", () =>
        HttpResponse.json(
          createDashboardAuthSession({
            role: "admin",
            permissions: ADMIN_PERMISSIONS,
            user: adminUser,
          }),
        ),
      ),
      http.get("/api/dashboard/overview", ({ request }) => {
        const isLite = new URL(request.url).searchParams.get("weeklyPace") === "false";
        if (isLite && denyStatusBar) {
          return HttpResponse.json(
            { error: { code: "permission_required", message: "Permission accounts:read required" } },
            { status: 403 },
          );
        }
        if (!isLite && failFull500) {
          return HttpResponse.json(
            { error: { code: "upstream_error", message: "Temporary overview outage" } },
            { status: 500 },
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            accounts: [
              createAccountSummary({
                accountId: "acc_full_dash",
                chatgptAccountId: "chatgpt_full_dash",
                displayName: "full-dashboard-owner@example.com",
                email: "full-dashboard-owner@example.com",
              }),
            ],
            weeklyCreditPace: null,
          }),
        );
      }),
      http.get("/api/dashboard/projections", () =>
        HttpResponse.json(
          createDashboardProjections({
            weeklyCreditPace: buildRunwayPace("projections-burn-secret"),
          }),
        ),
      ),
    );

    window.history.pushState({}, "", "/dashboard");
    const prodClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false, staleTime: 30_000, gcTime: 300_000 },
      },
    });
    const rendered = render(
      <QueryClientProvider client={prodClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>,
    );
    const unsubscribe = installAccessCacheEviction(prodClient);

    try {
      expect(await screen.findByText("projections-burn-secret")).toBeInTheDocument();
      expect(screen.getAllByText("full-dashboard-owner@example.com").length).toBeGreaterThan(0);

      // Ordinary 500 on full overview refetch keeps stale cached data rendered on /dashboard
      failFull500 = true;
      const fullOverviewQueries = prodClient
        .getQueryCache()
        .findAll({ queryKey: ["dashboard", "overview", "7d", "with-weekly-pace"] });
      expect(fullOverviewQueries).toHaveLength(1);
      await act(async () => {
        await fullOverviewQueries[0]?.fetch().catch(() => undefined);
      });
      expect(screen.getByText("projections-burn-secret")).toBeInTheDocument();
      expect(screen.getAllByText("full-dashboard-owner@example.com").length).toBeGreaterThan(0);

      // Sibling StatusBar 403 MUST immediately hide BOTH Overview AND Projections on /dashboard
      denyStatusBar = true;
      const statusBarQueries = prodClient
        .getQueryCache()
        .findAll({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"] });
      expect(statusBarQueries).toHaveLength(1);
      await act(async () => {
        await statusBarQueries[0]?.fetch().catch(() => undefined);
      });

      expect(await screen.findByText("Permission accounts:read required")).toBeInTheDocument();
      expect(screen.queryByText("projections-burn-secret")).not.toBeInTheDocument();
      expect(screen.queryByText("full-dashboard-owner@example.com")).not.toBeInTheDocument();
      expect(screen.queryByTestId("runway-attribution")).not.toBeInTheDocument();

      // ISSUE-14: ONLY StatusBar recovers with 200 (without key attribution); pre-denial /dashboard Overview & Projections MUST stay hidden!
      denyStatusBar = false;
      await act(async () => {
        await statusBarQueries[0]?.fetch();
      });
      expect(screen.queryByText("projections-burn-secret")).not.toBeInTheDocument();
      expect(screen.queryByText("full-dashboard-owner@example.com")).not.toBeInTheDocument();
      expect(screen.queryByTestId("runway-attribution")).not.toBeInTheDocument();
      expect(screen.getByText("Permission accounts:read required")).toBeInTheDocument();
    } finally {
      unsubscribe();
      rendered.unmount();
      prodClient.clear();
    }
  });

  it("keeps the selector and authorized 8h placeholder when switching to StatusBar-owned cached 1h after 8h recovers, including offline/paused and repeated window switches", async () => {
    const user = userEvent.setup();
    let deny1h = false;
    let holdPostRecovery1h = false;
    let releasePostRecovery1h: (() => void) | null = null;
    let releaseUncached4h: (() => void) | null = null;
    let phase8h: "initial" | "restored" = "initial";
    const adminUser = {
      id: "u-statusbar-1h-switch",
      username: "admin",
      displayName: null,
      role: { id: "role-admin", slug: "admin", name: "Admin", kind: "preset" },
    };

    act(() => {
      useAuthStore.setState({
        initialized: false,
        authenticated: false,
        role: "guest",
        user: null,
        permissions: [],
        canWrite: false,
      });
    });

    server.use(
      http.get("/api/dashboard-auth/session", () =>
        HttpResponse.json(
          createDashboardAuthSession({
            role: "admin",
            permissions: ADMIN_PERMISSIONS,
            user: adminUser,
          }),
        ),
      ),
      http.get("/api/dashboard/overview", async ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        if (win === "4h") {
          await new Promise<void>((resolve) => {
            releaseUncached4h = resolve;
          });
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: {
                window: "4h",
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: "k_4h_repeated",
                    name: "fresh-post-recovery-4h-key",
                    requestCount: 19,
                    errorCount: 0,
                    totalTokens: 4_800,
                    cachedInputTokens: 0,
                  },
                ],
              },
            }),
          );
        }
        if (win === "8h") {
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: {
                window: "8h",
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: phase8h === "restored" ? "k_8h_after" : "k_8h_before",
                    name: phase8h === "restored" ? "recovered-8h-key" : "initial-8h-key",
                    requestCount: 30,
                    errorCount: 0,
                    totalTokens: 7_000,
                    cachedInputTokens: 0,
                  },
                ],
              },
            }),
          );
        }
        // Default 1h query owned by StatusBar
        if (deny1h) {
          return HttpResponse.json(
            { error: { code: "permission_required", message: "Permission accounts:read required" } },
            { status: 403 },
          );
        }
        if (holdPostRecovery1h) {
          await new Promise<void>((resolve) => {
            releasePostRecovery1h = resolve;
          });
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: {
                window: "1h",
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: "k_1h_fresh",
                    name: "fresh-post-recovery-1h-key",
                    requestCount: 11,
                    errorCount: 0,
                    totalTokens: 3_100,
                    cachedInputTokens: 0,
                  },
                ],
              },
            }),
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              window: "1h",
              usedKeyCount: 1,
              rows: [
                {
                  apiKeyId: "k_1h_pre_denial",
                  name: "stale-pre-denial-1h-key",
                  requestCount: 9,
                  errorCount: 0,
                  totalTokens: 2_500,
                  cachedInputTokens: 0,
                },
              ],
            },
          }),
        );
      }),
    );

    window.history.pushState({}, "", "/dashboard/overview?apiKeyWindow=8h");
    const prodClient = new QueryClient({
      defaultOptions: {
        queries: { retry: 1, retryDelay: 0, staleTime: 30_000, gcTime: 300_000 },
      },
    });
    const rendered = render(
      <QueryClientProvider client={prodClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>,
    );
    const unsubscribe = installAccessCacheEviction(prodClient);

    try {
      const keysSection = await screen.findByRole("region", { name: "API keys in use" });
      expect(within(keysSection).getByText("initial-8h-key")).toBeInTheDocument();

      // 1. StatusBar's active 1h query gets 403 (keeping pre-denial 1h data + 403 error in cache)
      deny1h = true;
      const statusBar1hQueries = prodClient
        .getQueryCache()
        .findAll({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"] })
        .filter((query) => query.queryKey.length === 5);
      expect(statusBar1hQueries).toHaveLength(1);
      await act(async () => {
        await statusBar1hQueries[0]?.fetch().catch(() => undefined);
      });
      expect(await screen.findByText("Permission accounts:read required")).toBeInTheDocument();
      expect(screen.queryByText("initial-8h-key")).not.toBeInTheDocument();

      // 2. Recover ONLY 8h via Retry (StatusBar's 1h remains on pre-denial gen-0 cache + earlier 403)
      deny1h = false;
      holdPostRecovery1h = true;
      phase8h = "restored";
      await user.click(screen.getByRole("button", { name: "Retry" }));
      const restoredSection = await screen.findByRole("region", { name: "API keys in use" });
      expect(within(restoredSection).getByText("recovered-8h-key")).toBeInTheDocument();

      // 3a. ISSUE-17 (offline/paused): Switching to StatusBar-owned cached 1h while offline pauses
      // the refresh; selector stays mounted with authorized 8h placeholder and no historical 403!
      const windowGroup = within(restoredSection).getByRole("group", { name: "API keys activity window" });
      const btn1h = within(windowGroup).getByRole("button", { name: "1h" });
      const btn4h = within(windowGroup).getByRole("button", { name: "4h" });

      act(() => {
        onlineManager.setOnline(false);
      });
      await user.click(btn1h);

      expect(screen.queryByText("Permission accounts:read required")).not.toBeInTheDocument();
      expect(screen.queryByText("stale-pre-denial-1h-key")).not.toBeInTheDocument();
      expect(btn1h).toHaveAttribute("aria-pressed", "true");
      expect(within(restoredSection).getByText("Showing 8h data · loading 1h…")).toBeInTheDocument();
      expect(within(restoredSection).getByText("recovered-8h-key")).toBeInTheDocument();

      // 3b. Come back online so 1h fetch enters flight; still keeps selector + authorized 8h placeholder
      act(() => {
        onlineManager.setOnline(true);
      });
      await waitFor(() => expect(releasePostRecovery1h).not.toBeNull());
      expect(screen.queryByText("Permission accounts:read required")).not.toBeInTheDocument();
      expect(screen.queryByText("stale-pre-denial-1h-key")).not.toBeInTheDocument();
      expect(within(restoredSection).getByText("Showing 8h data · loading 1h…")).toBeInTheDocument();

      // 3c. ISSUE-17 (repeated switch before 1h settles): Switching to uncached 4h before 1h resolves
      // MUST still preserve the selector and authorized 8h placeholder instead of showing loading skeleton
      await user.click(btn4h);
      await waitFor(() => expect(releaseUncached4h).not.toBeNull());
      expect(screen.queryByTestId("dashboard-overview-loading")).not.toBeInTheDocument();
      expect(screen.queryByText("Permission accounts:read required")).not.toBeInTheDocument();
      expect(btn4h).toHaveAttribute("aria-pressed", "true");
      expect(within(restoredSection).getByText("Showing 8h data · loading 4h…")).toBeInTheDocument();
      expect(within(restoredSection).getByText("recovered-8h-key")).toBeInTheDocument();

      // 4. Releasing 4h renders fresh 4h cleanly, and switching to 1h (after releasing its fetch) settles 1h
      act(() => {
        releaseUncached4h?.();
      });
      expect(await within(restoredSection).findByText("fresh-post-recovery-4h-key")).toBeInTheDocument();
      expect(within(restoredSection).queryByText("Showing 8h data · loading 4h…")).not.toBeInTheDocument();

      await user.click(btn1h);
      act(() => {
        releasePostRecovery1h?.();
      });
      expect(await within(restoredSection).findByText("fresh-post-recovery-1h-key")).toBeInTheDocument();
      expect(within(restoredSection).queryByText("Showing 4h data · loading 1h…")).not.toBeInTheDocument();
    } finally {
      onlineManager.setOnline(true);
      unsubscribe();
      rendered.unmount();
      prodClient.clear();
    }
  });
});
