import { QueryClientProvider } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, delay, http } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import { KEY_DASHBOARD_API_KEY_STORAGE_KEY } from "@/features/key-dashboard/storage";
import { queryClient } from "@/lib/query-client";
import { createDashboardAuthSession } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";

const BASE = "/api/api-keys/key_1/dashboard";
const REMEMBERED = "sk-clb-remembered-by-holder";
const LOAD_FAILED = "Unable to load the API key dashboard.";
const ADMIN_REQUIRED = "Administrator access is required to view this key's dashboard.";

const profile = {
  name: "Alice laptop",
  keyPrefix: "sk-clb-alice…",
  isActive: true,
  createdAt: "2026-08-01T08:00:00Z",
  expiresAt: null,
  lastUsedAt: null,
  allowedModels: null,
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
const log = {
  requestedAt: "2026-09-03T12:00:00Z",
  requestId: "req-1",
  requestKind: "normal",
  clientApp: null,
  model: "gpt-5.1",
  transport: "http",
  upstreamTransport: null,
  serviceTier: null,
  requestedServiceTier: null,
  actualServiceTier: null,
  reasoningEffort: null,
  status: "ok",
  errorCode: null,
  tokens: 125,
  inputTokens: 100,
  outputTokens: 25,
  outputTokensRaw: 25,
  reasoningTokens: null,
  cachedInputTokens: null,
  costUsd: 0.01,
  costBreakdown: { inputUsd: null, cachedInputUsd: null, outputUsd: null, totalUsd: 0.01 },
  latencyMs: 500,
  latencyFirstTokenMs: 100,
  latencyQueueMs: null,
};
const group = {
  groupName: "Team A",
  from: "2026-08-11T12:00:00Z",
  until: "2026-09-10T12:00:00Z",
  members: ["Alice laptop", "Bob desktop"].map((name) => ({
    name,
    keyPrefix: "sk-clb-member…",
    isCurrentKey: name === "Alice laptop",
    requestCount: 3,
    totalTokens: 300,
    cachedInputTokens: 30,
    totalCostUsd: 0.3,
    dailyUsage: [{ date: "2026-09-10", totalTokens: 300, totalCostUsd: 0.3 }],
  })),
};

const failure = (status: number) =>
  HttpResponse.json({ error: { code: "failed", message: "Failed" } }, { status });

/** Serves the three endpoints; set `status` to make every later answer fail. */
function serveDashboard(overrides: { isActive?: boolean; expiresAt?: string } = {}) {
  const api = { status: 200, trendStatus: 200, total: 60, usage: usage as object, logsDelay: 0, overview: 0, logs: [] as string[], group: 0, authorization: [] as (string | null)[] };
  server.use(
    http.get(`${BASE}/overview`, ({ request }) => {
      api.overview += 1;
      api.authorization.push(request.headers.get("Authorization"));
      return api.status === 200
        ? HttpResponse.json({ profile: { ...profile, ...overrides }, usage: api.usage })
        : failure(api.status);
    }),
    http.get(`${BASE}/request-logs`, async ({ request }) => {
      const offset = new URL(request.url).searchParams.get("offset") ?? "";
      api.logs.push(offset);
      await delay(api.logsDelay);
      return api.status === 200
        ? HttpResponse.json({
          requests: Number(offset) < api.total ? [{ ...log, model: `model-at-${offset}` }] : [],
          total: api.total,
          hasMore: Number(offset) + 25 < api.total,
        })
        : failure(api.status);
    }),
    http.get(`${BASE}/usage-trend`, () => api.trendStatus === 200 && api.status === 200
      ? HttpResponse.json({
        hours: Array.from({ length: 168 }, (_, index) => ({
          start: new Date(Date.UTC(2026, 8, 3, 13 + index)).toISOString(), requestCount: 2, totalTokens: 10, totalCostUsd: 0.1,
        })),
      })
      : failure(api.status === 200 ? api.trendStatus : api.status)),
    http.get(`${BASE}/group`, () => {
      api.group += 1;
      return api.status === 200 ? HttpResponse.json(group) : failure(api.status);
    }),
  );
  return api;
}

const serveSession = (overrides: Parameters<typeof createDashboardAuthSession>[0]) =>
  server.use(http.get("/api/dashboard-auth/session", () => HttpResponse.json(createDashboardAuthSession(overrides))));

// The production client, so its retry policy applies to the rest of the application.
const renderApp = (path: string) => {
  window.history.pushState({}, "", path);
  return renderWithProviders(<QueryClientProvider client={queryClient}><App /></QueryClientProvider>);
};

const DASHBOARD_PATH = "/apis/key_1/dashboard";

describe("administrator view of a key dashboard", () => {
  beforeEach(() => {
    useAuthStore.setState(useAuthStore.getInitialState(), true);
    window.localStorage.setItem(KEY_DASHBOARD_API_KEY_STORAGE_KEY, REMEMBERED);
  });

  afterEach(() => {
    expect(window.localStorage.getItem(KEY_DASHBOARD_API_KEY_STORAGE_KEY)).toBe(REMEMBERED);
    window.localStorage.removeItem(KEY_DASHBOARD_API_KEY_STORAGE_KEY);
    window.localStorage.removeItem("codex-lb-apis-view-mode");
    useAuthStore.setState(useAuthStore.getInitialState(), true);
    queryClient.clear();
    vi.restoreAllMocks();
  });

  it.each(["detail", "list"])("opens the selected key from the APIs page in %s view", async (view) => {
    window.localStorage.setItem("codex-lb-apis-view-mode", view);
    const api = serveDashboard();
    const user = userEvent.setup();
    renderApp("/apis?selected=key_1");

    await user.click(await screen.findByRole("link", { name: "Open key dashboard" }));

    expect(await screen.findByRole("heading", { name: "Alice laptop" })).toBeInTheDocument();
    expect(window.location.pathname).toBe(DASHBOARD_PATH);
    expect(screen.getByText("sk-clb-alice…")).toBeInTheDocument();
    expect(api.authorization.every((value) => value === null)).toBe(true);
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual(["Overview", "Group keys"]);
    expect(screen.queryByRole("button", { name: "Disconnect" })).not.toBeInTheDocument();

    expect(api.group).toBe(0);
    await user.click(screen.getByRole("tab", { name: "Group keys" }));
    const selected = await screen.findByRole("rowheader", { name: /Alice laptop/ });
    expect(within(selected).getByText("Selected key")).toBeInTheDocument();
    expect(screen.queryByText("You")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to APIs" })).toHaveAttribute("href", "/apis?selected=key_1");
  });

  it("charts the key's usage beside its limits and removes it when access is lost", async () => {
    const api = serveDashboard();
    const user = userEvent.setup();
    renderApp(DASHBOARD_PATH);
    const chart = await screen.findByRole("region", { name: "Usage over time" });
    expect(await within(chart).findByText("Total 48 · peak 2/hour")).toBeInTheDocument();
    expect(screen.getByText("No usage limits are configured for this API key.")).toBeInTheDocument();
    api.trendStatus = 403;
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText(ADMIN_REQUIRED)).toBeInTheDocument();
    expect(screen.queryByText("Total 48 · peak 2/hour")).not.toBeInTheDocument();
  });

  it.each([
    [{ isActive: false }, "Inactive"],
    [{ expiresAt: "2026-08-02T08:00:00Z" }, "Expired"],
  ])("labels an unusable key %o", async (overrides, label) => {
    serveDashboard(overrides);
    renderApp(DASHBOARD_PATH);
    expect(await screen.findByText(label)).toBeInTheDocument();
    expect(screen.queryByText("Active")).not.toBeInTheDocument();
  });

  it("offers guests neither the action nor the data", async () => {
    serveSession({ role: "guest", permissions: ["read"], guestAccessEnabled: true });
    const api = serveDashboard();
    const view = renderApp("/apis?selected=key_1");
    expect(await screen.findByRole("button", { name: "Actions" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open key dashboard" })).not.toBeInTheDocument();
    view.unmount();

    renderApp(DASHBOARD_PATH);
    expect(await screen.findByText(ADMIN_REQUIRED)).toBeInTheDocument();
    expect(api.overview + api.logs.length + api.group).toBe(0);
  });

  it("requests nothing when the session cannot be loaded", async () => {
    server.use(http.get("/api/dashboard-auth/session", () => failure(500)));
    // AuthGate drops this promise; swallow only the rejection and keep the real state changes.
    const { refreshSession } = useAuthStore.getState();
    useAuthStore.setState({ refreshSession: () => refreshSession().catch(() => createDashboardAuthSession()) });
    const api = serveDashboard();
    renderApp(DASHBOARD_PATH);
    expect(await screen.findByText(ADMIN_REQUIRED)).toBeInTheDocument();
    expect(api.overview + api.logs.length).toBe(0);
  });

  it("opens a key whose limit exceeds the safe integer range", async () => {
    const api = serveDashboard();
    const huge = 2 ** 53;
    api.usage = {
      ...usage,
      limits: [{
        limit_type: "total_tokens",
        limit_window: "lifetime",
        max_value: huge,
        current_value: 0,
        remaining_value: huge,
        model_filter: null,
        reset_at: "2126-09-10T08:00:00Z",
        source: "api_key_limit",
      }],
    };
    renderApp(DASHBOARD_PATH);
    expect(await screen.findByRole("heading", { name: "Alice laptop" })).toBeInTheDocument();
  });

  it.each(["Overview", "Group keys"])("stays closed after a 401 on %s even when the session is still valid", async (tab) => {
    const api = serveDashboard();
    const user = userEvent.setup();
    renderApp(DASHBOARD_PATH);
    await screen.findByRole("heading", { name: "Alice laptop" });
    api.status = 401;
    if (tab === "Group keys") await user.click(screen.getByRole("tab", { name: tab }));
    else await user.click(screen.getByRole("button", { name: "Refresh" }));

    expect(await screen.findByText(ADMIN_REQUIRED)).toBeInTheDocument();
    const calls = api.overview + api.logs.length + api.group;
    api.status = 200;
    await delay(200);
    expect(screen.getByText(ADMIN_REQUIRED)).toBeInTheDocument();
    expect(screen.queryByText("Alice laptop")).not.toBeInTheDocument();
    expect(api.overview + api.logs.length + api.group).toBe(calls);
  });

  it("shows the login screen when a 401 means the session has ended", async () => {
    const api = serveDashboard();
    const user = userEvent.setup();
    renderApp(DASHBOARD_PATH);
    await screen.findByRole("heading", { name: "Alice laptop" });
    serveSession({ authenticated: false });
    api.status = 401;
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByLabelText("Password")).toBeInTheDocument();
    expect(screen.queryByText("Alice laptop")).not.toBeInTheDocument();
  });

  it("checks the session once when both Overview requests answer 401", async () => {
    let sessionChecks = 0;
    server.use(http.get("/api/dashboard-auth/session", () => {
      sessionChecks += 1;
      return HttpResponse.json(createDashboardAuthSession());
    }));
    // Reject both at once: over the mock network the first denial cancels the second request.
    const realFetch = window.fetch;
    vi.spyOn(window, "fetch").mockImplementation((input, init) =>
      String(input).includes(BASE) ? Promise.resolve(failure(401)) : realFetch(input, init));
    renderApp(DASHBOARD_PATH);
    expect(await screen.findByText(ADMIN_REQUIRED)).toBeInTheDocument();
    await delay(200);
    expect(sessionChecks).toBe(2); // sign-in, then one recheck
  });

  it("cancels the other Overview request when one fails", async () => {
    serveDashboard();
    let logsSignal: AbortSignal | undefined;
    server.use(
      http.get(`${BASE}/overview`, () => failure(500)),
      http.get(`${BASE}/request-logs`, async ({ request }) => {
        logsSignal = request.signal;
        await delay("infinite");
      }),
    );
    renderApp(DASHBOARD_PATH);
    expect(await screen.findByText(LOAD_FAILED)).toBeInTheDocument();
    await waitFor(() => expect(logsSignal?.aborted).toBe(true));
  });

  it("returns to the first log page when the current one no longer exists", async () => {
    const api = serveDashboard();
    const user = userEvent.setup();
    renderApp(DASHBOARD_PATH);
    await screen.findByText("model-at-0");
    await user.click(screen.getByRole("button", { name: "Next page" }));
    await screen.findByText("model-at-25");
    api.total = 25;
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("model-at-0")).toBeInTheDocument();
  });

  it("loads the group on a manual refresh after the first attempt failed", async () => {
    const api = serveDashboard();
    const user = userEvent.setup();
    renderApp(DASHBOARD_PATH);
    await screen.findByRole("heading", { name: "Alice laptop" });
    api.status = 500;
    await user.click(screen.getByRole("tab", { name: "Group keys" }));
    await screen.findByText(LOAD_FAILED);
    api.status = 200;
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("Bob desktop")).toBeInTheDocument();
  });

  it("keeps the current log page until the next one has loaded", async () => {
    const api = serveDashboard();
    api.total = 26;
    const user = userEvent.setup();
    renderApp(DASHBOARD_PATH);
    await screen.findByText("model-at-0");

    api.logsDelay = 150;
    await user.click(screen.getByRole("button", { name: "Next page" }));
    expect(screen.getByText("model-at-0")).toBeInTheDocument();
    const next = screen.getByRole("button", { name: "Next page" });
    if (!next.hasAttribute("disabled")) await user.click(next);
    expect(await screen.findByText("model-at-25")).toBeInTheDocument();
    expect(new Set(api.logs)).toEqual(new Set(["0", "25"]));

    api.logsDelay = 0;
    api.status = 500;
    await user.click(screen.getByRole("button", { name: "Previous page" }));
    expect(await screen.findByText(LOAD_FAILED)).toBeInTheDocument();
    expect(screen.getByText("model-at-25")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Alice laptop" })).toBeInTheDocument();
  });

  it("keeps the group through a failed manual refresh", async () => {
    const api = serveDashboard();
    const user = userEvent.setup();
    renderApp(DASHBOARD_PATH);
    await screen.findByRole("heading", { name: "Alice laptop" });
    await user.click(screen.getByRole("tab", { name: "Group keys" }));
    await screen.findByText("Bob desktop");
    api.status = 500;
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText(LOAD_FAILED)).toBeInTheDocument();
    expect(screen.getByText("Bob desktop")).toBeInTheDocument();
    api.status = 200;
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await waitFor(() => expect(screen.queryByText(LOAD_FAILED)).not.toBeInTheDocument());
  });

  describe("while it stays open", () => {
    let visibility: DocumentVisibilityState;
    beforeEach(() => {
      visibility = "visible";
      vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visibility);
      vi.useFakeTimers({ shouldAdvanceTime: true });
    });
    afterEach(() => {
      vi.useRealTimers();
    });
    const setupUser = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    const tick = (ms = 30_000) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

    it.each([
      [403, "Overview", ADMIN_REQUIRED],
      [404, "Overview", "This API key no longer exists."],
      [403, "Group keys", ADMIN_REQUIRED],
      [404, "Group keys", "This API key no longer exists."],
    ])("removes the data for good after a %i on %s", async (status, tab, message) => {
      const api = serveDashboard();
      const user = setupUser();
      renderApp(DASHBOARD_PATH);
      await screen.findByRole("heading", { name: "Alice laptop" });
      if (tab === "Group keys") {
        await user.click(screen.getByRole("tab", { name: tab }));
        await screen.findByText("Bob desktop");
      }

      api.status = status;
      await tick();
      expect(await screen.findByText(message)).toBeInTheDocument();
      api.status = 500;
      await tick(65_000);
      expect(screen.getByText(message)).toBeInTheDocument();
      expect(screen.queryByText("Alice laptop")).not.toBeInTheDocument();
      expect(screen.queryByText("Bob desktop")).not.toBeInTheDocument();
    });

    it("keeps the data through a server error and recovers", async () => {
      const api = serveDashboard();
      renderApp(DASHBOARD_PATH);
      await screen.findByRole("heading", { name: "Alice laptop" });
      api.status = 500;
      await tick(35_000);
      expect(await screen.findByText(LOAD_FAILED)).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: "Alice laptop" })).toBeInTheDocument();
      api.status = 200;
      await tick();
      await waitFor(() => expect(screen.queryByText(LOAD_FAILED)).not.toBeInTheDocument());
    });

    it("recovers the group by itself after the first attempt failed", async () => {
      const api = serveDashboard();
      const user = setupUser();
      renderApp(DASHBOARD_PATH);
      await screen.findByRole("heading", { name: "Alice laptop" });
      api.status = 500;
      await user.click(screen.getByRole("tab", { name: "Group keys" }));
      await screen.findByText(LOAD_FAILED);
      await tick();
      expect(screen.getByText(LOAD_FAILED)).toBeInTheDocument();
      api.status = 200;
      await tick();
      expect(await screen.findByText("Bob desktop")).toBeInTheDocument();
    });

    it("relabels a key that expires while it is shown", async () => {
      serveDashboard({ expiresAt: new Date(Date.now() + 15_000).toISOString() });
      renderApp(DASHBOARD_PATH);
      expect(await screen.findByText("Active")).toBeInTheDocument();
      await tick();
      expect(await screen.findByText("Expired")).toBeInTheDocument();
    });

    it("refreshes only the visible tab and leaves a later log page alone", async () => {
      const api = serveDashboard();
      const user = setupUser();
      renderApp(DASHBOARD_PATH);
      await screen.findByRole("heading", { name: "Alice laptop" });
      await waitFor(() => expect(api.logs).toEqual(["0"]));
      await tick();
      expect(api.overview).toBe(2);
      expect(api.logs).toEqual(["0", "0"]);

      visibility = "hidden";
      await tick(90_000);
      expect(api.overview).toBe(2);
      visibility = "visible";
      await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
      await waitFor(() => expect(api.overview).toBe(3));

      await user.click(screen.getByRole("button", { name: "Next page" }));
      await waitFor(() => expect(api.logs.at(-1)).toBe("25"));
      const logCalls = api.logs.length;
      await tick();
      expect(api.overview).toBeGreaterThan(3);
      expect(api.logs).toHaveLength(logCalls);

      await user.click(screen.getByRole("tab", { name: "Group keys" }));
      await screen.findByText("Bob desktop");
      const overviewCalls = api.overview;
      await tick();
      expect(api.group).toBe(2);
      expect(api.overview).toBe(overviewCalls);
    });
  });
});
