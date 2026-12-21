import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { createElement, type PropsWithChildren } from "react";
import { describe, expect, it, vi } from "vitest";

import type { ApiKeyUsageWindow } from "@/features/dashboard/schemas";
import { createDashboardOverview } from "@/test/mocks/factories";

import { useDashboard, useDashboardProjections } from "@/features/dashboard/hooks/use-dashboard";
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
  it("loads dashboard overview via MSW and configures the selected refetch cadence", async () => {
    useDashboardPreferencesStore.setState({ refreshSeconds: 15 });
    const queryClient = createTestQueryClient();
    const { result } = renderHook(() => useDashboard("30d"), {
      wrapper: createWrapper(queryClient),
    });

    expect(result.current.isLoading || result.current.isPending).toBe(true);

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.accounts.length).toBeGreaterThan(0);

    const query = queryClient.getQueryCache().find({ queryKey: ["dashboard", "overview", "30d"] });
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
    expect(queryClient.getQueryCache().find({ queryKey: ["dashboard", "overview", "7d"], exact: true })).toBeUndefined();
    const query = queryClient
      .getQueryCache()
      .find({ queryKey: ["dashboard", "overview", "7d", "without-weekly-pace"], exact: true });
    expect((query?.options as { refetchInterval?: unknown } | undefined)?.refetchInterval).toBe(60_000);
  });

  it("applies the selected cadence to projection polling", () => {
    useDashboardPreferencesStore.setState({ refreshSeconds: 5 });
    const queryClient = createTestQueryClient();

    renderHook(() => useDashboardProjections(false), {
      wrapper: createWrapper(queryClient),
    });

    const query = queryClient.getQueryCache().find({ queryKey: ["dashboard", "projections"] });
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
});

describe("useDashboard API key window", () => {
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
        ({ win }: { win: ApiKeyUsageWindow }) => useDashboard("7d", { weeklyPace: false, apiKeyWindow: win }),
        { initialProps: { win: "1h" as ApiKeyUsageWindow }, wrapper: createWrapper(prodClient) },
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
      expect(overviewKeys.map((key) => key.slice(4))).toEqual(
        expect.arrayContaining([[], ["api-key-window", "8h"], ["api-key-window", "today", "America/Los_Angeles"], ["api-key-window", "today", "America/New_York"]]),
      );
      expect(overviewKeys).toHaveLength(4);
    } finally {
      spy.mockRestore();
      prodClient.clear();
    }
  });

  it("keeps data only across API key window changes and aborts the abandoned window request", async () => {
    const signals = new Map<string, AbortSignal>();
    let release8h = () => {};
    server.use(
      http.get("/api/dashboard/overview", async ({ request }) => {
        const url = new URL(request.url);
        const win = url.searchParams.get("apiKeyWindow") ?? "1h";
        signals.set(`${url.searchParams.get("weeklyPace") ?? "true"}:${win}`, request.signal);
        if (win === "8h") {
          await new Promise<void>((resolve) => {
            release8h = resolve;
          });
        }
        return HttpResponse.json(createDashboardOverview());
      }),
    );
    const queryClient = createTestQueryClient();
    const { result, rerender } = renderHook(
      ({ weeklyPace, apiKeyWindow }: { weeklyPace: boolean; apiKeyWindow: ApiKeyUsageWindow }) =>
        useDashboard("7d", { weeklyPace, apiKeyWindow }),
      { wrapper: createWrapper(queryClient), initialProps: { weeklyPace: false, apiKeyWindow: "1h" } },
    );
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    // Same mode, other window: the previous overview stays on screen as placeholder data.
    rerender({ weeklyPace: false, apiKeyWindow: "8h" });
    await waitFor(() => expect(signals.has("false:8h")).toBe(true));
    expect(result.current.isPlaceholderData).toBe(true);

    // Leaving the pending window aborts its request.
    rerender({ weeklyPace: false, apiKeyWindow: "4h" });
    await waitFor(() => expect(signals.get("false:8h")?.aborted).toBe(true));
    release8h();
    await waitFor(() => expect(result.current.isPlaceholderData).toBe(false));

    // Lite to full mode never reuses lite data, which omits the weekly pace.
    rerender({ weeklyPace: true, apiKeyWindow: "4h" });
    expect(result.current.isPlaceholderData).toBe(false);
  });
});
