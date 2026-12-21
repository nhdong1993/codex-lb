import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, renderHook, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { createElement, useLayoutEffect, type PropsWithChildren } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { installAccessCacheEviction } from "@/features/auth/access-cache-eviction";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import { useDashboard, useDashboardProjections } from "@/features/dashboard/hooks/use-dashboard";
import { ADMIN_PERMISSIONS, createDashboardAuthSession, createDashboardOverview } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { useDashboardPreferencesStore } from "@/hooks/use-dashboard-preferences";

function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        gcTime: 0,
      },
    },
  });
}

function createWrapper(queryClient: QueryClient) {
  return function Wrapper({ children }: PropsWithChildren) {
    return createElement(QueryClientProvider, { client: queryClient }, children);
  };
}

describe("useDashboard", () => {
  afterEach(() => {
    useAuthStore.setState({ role: "guest", permissions: [], user: null });
  });
  it("loads dashboard overview via MSW and configures the selected refetch cadence", async () => {
    useDashboardPreferencesStore.setState({ refreshSeconds: 15 });
    const queryClient = createTestQueryClient();
    const { result } = renderHook(() => useDashboard("30d"), {
      wrapper: createWrapper(queryClient),
    });

    expect(result.current.isLoading || result.current.isPending).toBe(true);

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.accounts.length).toBeGreaterThan(0);

    const query = queryClient.getQueryCache().find({ queryKey: ["dashboard", "overview", "30d"], exact: false });
    const refetchInterval = (query?.options as { refetchInterval?: unknown } | undefined)
      ?.refetchInterval;
    expect(refetchInterval).toBe(15_000);
  });

  it("passes timeframe to the overview endpoint", async () => {
    let requestedTimeframe: string | null = null;
    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        requestedTimeframe = new URL(request.url).searchParams.get("timeframe");
        return HttpResponse.json({
          lastSyncAt: "2026-01-01T00:00:00Z",
          timeframe: { key: "1d", windowMinutes: 1440, bucketSeconds: 3600, bucketCount: 24 },
          accounts: [],
          summary: {
            primaryWindow: {
              remainingPercent: 80,
              capacityCredits: 100,
              remainingCredits: 80,
              resetAt: "2026-01-01T00:00:00Z",
              windowMinutes: 300,
            },
            secondaryWindow: null,
            cost: { currency: "USD", totalUsd: 0 },
            metrics: null,
          },
          windows: {
            primary: { windowKey: "primary", windowMinutes: 300, accounts: [] },
            secondary: null,
          },
          trends: { requests: [], tokens: [], cost: [], errorRate: [] },
        });
      }),
    );

    const queryClient = createTestQueryClient();
    const { result } = renderHook(() => useDashboard("1d"), {
      wrapper: createWrapper(queryClient),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(requestedTimeframe).toBe("1d");
  });

  it("asks for the overview without weekly pace under its own key every 60 seconds", async () => {
    useDashboardPreferencesStore.setState({ refreshSeconds: 15 });
    let weeklyPace: string | null = null;
    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        weeklyPace = new URL(request.url).searchParams.get("weeklyPace");
        return undefined;
      }),
    );
    const queryClient = createTestQueryClient();
    const { result } = renderHook(() => useDashboard("7d", { weeklyPace: false }), {
      wrapper: createWrapper(queryClient),
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(weeklyPace).toBe("false");
    expect(
      queryClient.getQueryCache().find({ queryKey: ["dashboard", "overview", "7d", "with-weekly-pace"], exact: false }),
    ).toBeUndefined();
    const query = queryClient
      .getQueryCache()
      .find({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"], exact: false });
    expect((query?.options as { refetchInterval?: unknown } | undefined)?.refetchInterval).toBe(60_000);
  });

  it("applies the selected cadence to projection polling", () => {
    useDashboardPreferencesStore.setState({ refreshSeconds: 5 });
    const queryClient = createTestQueryClient();

    renderHook(() => useDashboardProjections(false), {
      wrapper: createWrapper(queryClient),
    });

    const query = queryClient.getQueryCache().find({ queryKey: ["dashboard", "projections"], exact: false });
    const refetchInterval = (query?.options as { refetchInterval?: unknown } | undefined)
      ?.refetchInterval;
    expect(refetchInterval).toBe(5_000);
  });

  it("exposes error state on request failure", async () => {
    server.use(
      http.get("/api/dashboard/overview", () =>
        HttpResponse.json(
          {
            error: {
              code: "overview_failed",
              message: "overview failed",
            },
          },
          { status: 500 },
        ),
      ),
    );

    const queryClient = createTestQueryClient();
    const { result } = renderHook(() => useDashboard("7d"), {
      wrapper: createWrapper(queryClient),
    });

    await waitFor(() => expect(result.current.isError).toBe(true));
  });

  it("forwards AbortSignal and scopes query keys by principal and api_keys:read:all access", async () => {
    let overviewSignal: AbortSignal | undefined;
    let projectionsSignal: AbortSignal | undefined;
    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        overviewSignal = request.signal;
        return new Promise(() => undefined);
      }),
      http.get("/api/dashboard/projections", ({ request }) => {
        projectionsSignal = request.signal;
        return new Promise(() => undefined);
      }),
    );

    useAuthStore.setState({
      authenticated: true,
      role: "admin",
      permissions: ["read", "accounts:read:all", "accounts:write:all", "api_keys:read:all"],
      user: {
        id: "u-a",
        username: "alice",
        displayName: null,
        role: { id: "r1", slug: "admin", name: "Admin", kind: "preset" },
      },
    });
    const queryClient = createTestQueryClient();
    const overviewHook = renderHook(() => useDashboard("7d", { weeklyPace: false }), {
      wrapper: createWrapper(queryClient),
    });
    const projectionsHook = renderHook(() => useDashboardProjections(true), {
      wrapper: createWrapper(queryClient),
    });

    await waitFor(() => {
      expect(overviewSignal).toBeDefined();
      expect(projectionsSignal).toBeDefined();
    });

    await queryClient.cancelQueries({ queryKey: ["dashboard"] });
    expect(overviewSignal?.aborted).toBe(true);
    expect(projectionsSignal?.aborted).toBe(true);

    const keysBefore = queryClient.getQueryCache().getAll().map((q) => q.queryKey);
    expect(
      keysBefore.some((k) =>
        k.some(
          (segment) =>
            typeof segment === "string" &&
            segment.includes("u-a|r1|admin") &&
            segment.includes("api_keys_read=all") &&
            segment.includes("accounts_write=all"),
        ),
      ),
    ).toBe(true);

    overviewHook.unmount();
    projectionsHook.unmount();
  });

  it("omits apiKeyWindow on default 1h, sends non-default apiKeyWindow, and restricts placeholderData to same session+timeframe", async () => {
    const requestedParams: Array<string | null> = [];
    const deferred: { release4h: (() => void) | null } = { release4h: null };
    server.use(
      http.get("/api/dashboard/overview", async ({ request }) => {
        const win = new URL(request.url).searchParams.get("apiKeyWindow");
        requestedParams.push(win);
        if (win === "4h") {
          await new Promise<void>((resolve) => {
            deferred.release4h = resolve;
          });
        }
        return undefined;
      }),
    );

    const queryClient = createTestQueryClient();
    const initialProps: { tf: "7d" | "30d"; win: "1h" | "4h" } = { tf: "7d", win: "1h" };
    const { result, rerender } = renderHook(
      ({ tf, win }: { tf: "7d" | "30d"; win: "1h" | "4h" }) =>
        useDashboard(tf, { weeklyPace: false, apiKeyWindow: win }),
      {
        initialProps,
        wrapper: createWrapper(queryClient),
      },
    );

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(requestedParams).toEqual([null]);

    // Switching only apiKeyWindow within the same session+timeframe keeps placeholderData smoothly
    rerender({ tf: "7d", win: "4h" });
    await waitFor(() => expect(deferred.release4h).not.toBeNull());
    expect(result.current.isPlaceholderData).toBe(true);
    expect(result.current.data).toBeDefined();

    // Switching timeframe drops placeholderData
    rerender({ tf: "30d", win: "4h" });
    expect(result.current.isPlaceholderData).toBe(false);
    deferred.release4h?.();
  });

  it("sends the browser timezone only for Today and keys the Today cache entry by timezone", async () => {
    const requests: Array<{ win: string | null; tz: string | null }> = [];
    server.use(
      http.get("/api/dashboard/overview", ({ request }) => {
        const params = new URL(request.url).searchParams;
        requests.push({ win: params.get("apiKeyWindow"), tz: params.get("timezone") });
        return undefined;
      }),
    );
    const realResolvedOptions = Intl.DateTimeFormat.prototype.resolvedOptions;
    let zone = "America/Los_Angeles";
    const spy = vi
      .spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions")
      .mockImplementation(function (this: Intl.DateTimeFormat) {
        return { ...realResolvedOptions.call(this), timeZone: zone };
      });
    const prodClient = new QueryClient({
      defaultOptions: { queries: { retry: false, staleTime: 30_000, gcTime: 300_000 } },
    });
    try {
      const { result, rerender } = renderHook(
        ({ win }: { win: "1h" | "8h" | "today" }) => useDashboard("7d", { weeklyPace: false, apiKeyWindow: win }),
        { initialProps: { win: "1h" as "1h" | "8h" | "today" }, wrapper: createWrapper(prodClient) },
      );
      await waitFor(() => expect(result.current.isSuccess).toBe(true));
      rerender({ win: "8h" });
      await waitFor(() => expect(requests).toHaveLength(2));
      rerender({ win: "today" });
      await waitFor(() => expect(requests).toHaveLength(3));
      zone = "America/New_York";
      rerender({ win: "today" });
      await waitFor(() => expect(requests).toHaveLength(4));

      expect(requests).toEqual([
        { win: null, tz: null },
        { win: "8h", tz: null },
        { win: "today", tz: "America/Los_Angeles" },
        { win: "today", tz: "America/New_York" },
      ]);
      const overviewKeys = prodClient
        .getQueryCache()
        .getAll()
        .map((query) => query.queryKey)
        .filter((key) => key[1] === "overview");
      expect(overviewKeys.map((key) => key.slice(5))).toEqual(
        expect.arrayContaining([[], ["8h"], ["today", "America/Los_Angeles"], ["today", "America/New_York"]]),
      );
      expect(overviewKeys).toHaveLength(4);
    } finally {
      spy.mockRestore();
      prodClient.clear();
    }
  });

  it("never carries placeholderData across authorization fingerprint changes", async () => {
    const deferred: { releaseNext: (() => void) | null } = { releaseNext: null };
    useAuthStore.setState({
      authenticated: true,
      role: "admin",
      permissions: ["read", "accounts:read:all", "accounts:write:all", "api_keys:read:all"],
      user: {
        id: "u-a",
        username: "alice",
        displayName: null,
        role: { id: "r1", slug: "admin", name: "Admin", kind: "preset" },
      },
    });
    let callCount = 0;
    server.use(
      http.get("/api/dashboard/overview", async () => {
        callCount += 1;
        if (callCount > 1) {
          await new Promise<void>((resolve) => {
            deferred.releaseNext = resolve;
          });
        }
        return undefined;
      }),
    );

    const queryClient = createTestQueryClient();
    const initialProps: { win: "1h" | "4h" } = { win: "1h" };
    const { result, rerender } = renderHook(
      ({ win }: { win: "1h" | "4h" }) => useDashboard("7d", { weeklyPace: false, apiKeyWindow: win }),
      {
        initialProps,
        wrapper: createWrapper(queryClient),
      },
    );

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toBeDefined();

    // Transition principal / drop api_keys:read:all while switching window: placeholderData MUST NOT carry over
    useAuthStore.setState({
      authenticated: true,
      role: "guest",
      permissions: ["read", "accounts:read:all"],
      user: {
        id: "u-b",
        username: "bob",
        displayName: null,
        role: { id: "r2", slug: "viewer", name: "Viewer", kind: "preset" },
      },
    });
    rerender({ win: "4h" });
    await waitFor(() => expect(deferred.releaseNext).not.toBeNull());
    expect(result.current.isPlaceholderData).toBe(false);
    expect(result.current.data).toBeUndefined();
    deferred.releaseNext?.();
  });

  it("never commits a pre-denial payload during recovery when the replacement omits sensitive fields, and supports structurally identical recovery", async () => {
    const adminUser = {
      id: "u-atomic-recovery",
      username: "admin",
      displayName: null,
      role: { id: "role-admin", slug: "admin", name: "Admin", kind: "preset" as const },
    };
    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ADMIN_PERMISSIONS,
      user: adminUser,
    });
    const initial8hPayload = createDashboardOverview({
      apiKeyUsage: {
        window: "8h",
        usedKeyCount: 1,
        rows: [
          {
            apiKeyId: "k_secret_pre_denial",
            name: "pre-denial-secret-key",
            requestCount: 40,
            errorCount: 0,
            totalTokens: 9_000,
            cachedInputTokens: 0,
          },
        ],
      },
    });
    const redacted8hPayload = createDashboardOverview({
      apiKeyUsage: null,
    });

    let deny1h = false;
    let phase8h: "initial" | "redacted" | "identical" = "initial";
    let releaseRecovery8h: (() => void) | null = null;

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
        if (win === "8h") {
          if (phase8h === "redacted") {
            return HttpResponse.json(redacted8hPayload);
          }
          if (phase8h === "identical") {
            await new Promise<void>((resolve) => {
              releaseRecovery8h = resolve;
            });
            return HttpResponse.json(structuredClone(redacted8hPayload));
          }
          return HttpResponse.json(initial8hPayload);
        }
        if (deny1h) {
          return HttpResponse.json(
            { error: { code: "permission_required", message: "Permission accounts:read required" } },
            { status: 403 },
          );
        }
        return HttpResponse.json(createDashboardOverview({ apiKeyUsage: { window: "1h", usedKeyCount: 0, rows: [] } }));
      }),
    );

    const commits: Array<{ status: string; firstKeyName: string | null; accountCount: number }> = [];
    function Consumer8h() {
      const query = useDashboard("7d", { weeklyPace: false, apiKeyWindow: "8h" });
      const firstKeyName = query.data?.apiKeyUsage?.rows[0]?.name ?? null;
      const accountCount = query.data?.accounts.length ?? 0;
      useLayoutEffect(() => {
        commits.push({ status: query.status, firstKeyName, accountCount });
      });
      return createElement("div", { "data-testid": "consumer-8h" }, `${query.status}:${firstKeyName ?? "none"}`);
    }
    function Sibling1h() {
      useDashboard("7d", { weeklyPace: false, apiKeyWindow: "1h" });
      return null;
    }

    // Use production-like caching & default structuralSharing to test atomic generation commit
    const prodClient = new QueryClient({
      defaultOptions: {
        queries: { retry: 1, retryDelay: 0, staleTime: 30_000, gcTime: 300_000 },
      },
    });
    const rendered = render(
      createElement(
        QueryClientProvider,
        { client: prodClient },
        createElement(Consumer8h),
        createElement(Sibling1h),
      ),
    );

    try {
      await waitFor(() =>
        expect(rendered.getByTestId("consumer-8h").textContent).toBe("success:pre-denial-secret-key"),
      );

      // 1. Sibling 1h gets 403 -> gen increments to 1, 8h hides pre-denial payload immediately
      deny1h = true;
      const sibling1hQuery = prodClient
        .getQueryCache()
        .findAll({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"] })
        .find((q) => q.queryKey.length === 5);
      const query8h = prodClient
        .getQueryCache()
        .findAll({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"] })
        .find((q) => q.queryKey.length === 6 && q.queryKey[5] === "8h");
      expect(sibling1hQuery).toBeDefined();
      expect(query8h).toBeDefined();

      await act(async () => {
        await sibling1hQuery!.fetch().catch(() => undefined);
      });
      await waitFor(() => expect(rendered.getByTestId("consumer-8h").textContent).toBe("error:none"));

      // 2. Recover 8h with a redacted payload (apiKeyUsage: null): ZERO committed renders may contain pre-denial-secret-key
      commits.length = 0;
      phase8h = "redacted";
      await act(async () => {
        await query8h!.fetch();
      });
      await waitFor(() => expect(rendered.getByTestId("consumer-8h").textContent).toBe("success:none"));
      expect(commits.length).toBeGreaterThan(0);
      expect(commits.some((commit) => commit.firstKeyName === "pre-denial-secret-key")).toBe(false);
      expect(commits[commits.length - 1]).toEqual({
        status: "success",
        firstKeyName: null,
        accountCount: redacted8hPayload.accounts.length,
      });

      // 3. Deny again (gen 2), then recover with a structurally identical (deep-equal) payload:
      // must remain masked while in flight, then commit success cleanly under default structuralSharing.
      await act(async () => {
        await sibling1hQuery!.fetch().catch(() => undefined);
      });
      await waitFor(() => expect(rendered.getByTestId("consumer-8h").textContent).toBe("error:none"));

      commits.length = 0;
      phase8h = "identical";
      const identicalFetch = query8h!.fetch();
      await waitFor(() => expect(releaseRecovery8h).not.toBeNull());
      expect(commits.some((commit) => commit.status === "success")).toBe(false);

      await act(async () => {
        releaseRecovery8h?.();
        await identicalFetch;
      });
      await waitFor(() => expect(rendered.getByTestId("consumer-8h").textContent).toBe("success:none"));
      expect(commits[commits.length - 1]).toEqual({
        status: "success",
        firstKeyName: null,
        accountCount: redacted8hPayload.accounts.length,
      });
    } finally {
      rendered.unmount();
      prodClient.clear();
    }
  });

  it("unwraps generation tags and enforces denial masking on awaited refetch() for both Overview and Projections", async () => {
    let denyOverview = false;
    server.use(
      http.get("/api/dashboard/overview", () => {
        if (denyOverview) {
          return HttpResponse.json(
            { error: { code: "permission_required", message: "Permission accounts:read required" } },
            { status: 403 },
          );
        }
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              window: "8h",
              usedKeyCount: 1,
              rows: [
                {
                  apiKeyId: "k_refetch_8h",
                  name: "plain-refetch-key",
                  requestCount: 12,
                  errorCount: 0,
                  totalTokens: 2_400,
                  cachedInputTokens: 0,
                },
              ],
            },
          }),
        );
      }),
    );

    const queryClient = createTestQueryClient();
    const overviewHook = renderHook(() => useDashboard("7d", { weeklyPace: false, apiKeyWindow: "8h" }), {
      wrapper: createWrapper(queryClient),
    });
    const projectionsHook = renderHook(() => useDashboardProjections(true), {
      wrapper: createWrapper(queryClient),
    });

    try {
      await waitFor(() => {
        expect(overviewHook.result.current.isSuccess).toBe(true);
        expect(projectionsHook.result.current.isSuccess).toBe(true);
      });

      const overviewRefetched = await overviewHook.result.current.refetch();
      expect(overviewRefetched.isSuccess).toBe(true);
      expect(overviewRefetched.data).toBeDefined();
      expect("__dashboardGen" in (overviewRefetched.data as object)).toBe(false);
      expect(overviewRefetched.data?.apiKeyUsage?.window).toBe("8h");
      expect(overviewRefetched.data?.apiKeyUsage?.rows[0]?.name).toBe("plain-refetch-key");

      const projectionsRefetched = await projectionsHook.result.current.refetch();
      expect(projectionsRefetched.isSuccess).toBe(true);
      expect(projectionsRefetched.data).toBeDefined();
      expect("__dashboardGen" in (projectionsRefetched.data as object)).toBe(false);
      expect(projectionsRefetched.data?.weeklyCreditPace).toBeDefined();

      // When refetch encounters a 403 denial, awaited refetch() MUST also mask previous data
      denyOverview = true;
      const deniedRefetch = await overviewHook.result.current.refetch();
      expect(deniedRefetch.status).toBe("error");
      expect(deniedRefetch.isError).toBe(true);
      expect(deniedRefetch.data).toBeUndefined();
      expect(deniedRefetch.error?.message).toBe("Permission accounts:read required");
    } finally {
      overviewHook.unmount();
      projectionsHook.unmount();
      queryClient.clear();
    }
  });

  it("discards awaited refetch results across session switches for both in-flight cancellations and retained callbacks (ISSUE-20)", async () => {
    const adminA = {
      id: "u-refetch-a",
      username: "alice",
      displayName: null,
      role: { id: "r-admin", slug: "admin", name: "Admin", kind: "preset" as const },
    };
    const adminB = {
      id: "u-refetch-b",
      username: "bob",
      displayName: null,
      role: { id: "r-admin", slug: "admin", name: "Admin", kind: "preset" as const },
    };
    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ADMIN_PERMISSIONS,
      user: adminA,
    });

    let phase: "a-initial" | "a-inflight" | "b-initial" | "b-deny" | "b-503" = "a-initial";
    const deferred: { releaseAInflight: (() => void) | null } = { releaseAInflight: null };

    server.use(
      http.get("/api/dashboard-auth/session", () =>
        HttpResponse.json(
          createDashboardAuthSession({
            role: "admin",
            permissions: ADMIN_PERMISSIONS,
            user: useAuthStore.getState().user ?? adminB,
          }),
        ),
      ),
      http.get("/api/dashboard/overview", async () => {
        if (phase === "a-inflight") {
          await new Promise<void>((resolve) => {
            deferred.releaseAInflight = resolve;
          });
          return HttpResponse.json(
            createDashboardOverview({
              apiKeyUsage: {
                window: "8h",
                usedKeyCount: 1,
                rows: [
                  {
                    apiKeyId: "k_a_late",
                    name: "secret-a-late-payload",
                    requestCount: 5,
                    errorCount: 0,
                    totalTokens: 1_000,
                    cachedInputTokens: 0,
                  },
                ],
              },
            }),
          );
        }
        if (phase === "b-deny") {
          return HttpResponse.json(
            { error: { code: "permission_required", message: "Permission accounts:read required" } },
            { status: 403 },
          );
        }
        if (phase === "b-503") {
          return HttpResponse.json(
            { error: { code: "upstream_down", message: "Service unavailable" } },
            { status: 503 },
          );
        }
        const marker = phase === "a-initial" ? "cached-a-secret" : "cached-b-secret";
        return HttpResponse.json(
          createDashboardOverview({
            apiKeyUsage: {
              window: "8h",
              usedKeyCount: 1,
              rows: [
                {
                  apiKeyId: `k_${marker}`,
                  name: marker,
                  requestCount: 10,
                  errorCount: 0,
                  totalTokens: 2_000,
                  cachedInputTokens: 0,
                },
              ],
            },
          }),
        );
      }),
    );

    const prodClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false, staleTime: 30_000, gcTime: 300_000 },
      },
    });
    const unsubscribe = installAccessCacheEviction(prodClient);
    const overviewHook = renderHook(() => useDashboard("7d", { weeklyPace: false, apiKeyWindow: "8h" }), {
      wrapper: createWrapper(prodClient),
    });

    try {
      await waitFor(() =>
        expect(overviewHook.result.current.data?.apiKeyUsage?.rows[0]?.name).toBe("cached-a-secret"),
      );

      // 1. Start an in-flight refetch under session A and retain its callback
      const retainedRefetchA = overviewHook.result.current.refetch;
      phase = "a-inflight";
      const inFlightAPromise = retainedRefetchA();
      await waitFor(() => expect(deferred.releaseAInflight).not.toBeNull());

      // Switch session A -> B while refetch A is in flight (evicting A's cache entry)
      phase = "b-initial";
      act(() => {
        useAuthStore.setState({ user: adminB });
      });
      deferred.releaseAInflight?.();

      const inFlightAResult = await inFlightAPromise;
      expect(inFlightAResult.data).toBeUndefined();
      expect(inFlightAResult.isSuccess).toBe(false);

      // Wait for session B to load its own data, then deny B and switch server to 503
      await waitFor(() =>
        expect(overviewHook.result.current.data?.apiKeyUsage?.rows[0]?.name).toBe("cached-b-secret"),
      );
      phase = "b-deny";
      const deniedBResult = await overviewHook.result.current.refetch();
      expect(deniedBResult.data).toBeUndefined();
      expect(deniedBResult.isError).toBe(true);

      // 2. Invoking the retained session-A refetch callback while observer serves denied session B
      // MUST NOT leak B's cached marker or evaluate B against A's denial scope.
      phase = "b-503";
      const staleCallbackResult = await retainedRefetchA();
      expect(staleCallbackResult.data).toBeUndefined();
      expect(staleCallbackResult.isSuccess).toBe(false);
    } finally {
      unsubscribe();
      overviewHook.unmount();
      prodClient.clear();
    }
  });
});
