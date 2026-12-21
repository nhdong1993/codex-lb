import { useQuery, useQueryClient } from "@tanstack/react-query";

import { reconcileDashboardQuery, resetReconciliationGeneration } from "@/features/accounts/reset-reconciliation";
import { getDashboardOverview, getDashboardProjections } from "@/features/dashboard/api";
import {
  DEFAULT_API_KEY_USAGE_WINDOW,
  DEFAULT_OVERVIEW_TIMEFRAME,
  type ApiKeyUsageWindow,
  type OverviewTimeframe,
} from "@/features/dashboard/schemas";
import { useDashboardPreferencesStore } from "@/hooks/use-dashboard-preferences";

// Without the weekly pace card the response carries account usage, which the server refreshes every 60 s.
const WITHOUT_WEEKLY_PACE_REFETCH_MS = 60_000;

export function useDashboard(
  timeframe: OverviewTimeframe = DEFAULT_OVERVIEW_TIMEFRAME,
  {
    weeklyPace = true,
    apiKeyWindow = DEFAULT_API_KEY_USAGE_WINDOW,
  }: { weeklyPace?: boolean; apiKeyWindow?: ApiKeyUsageWindow } = {},
) {
  const queryClient = useQueryClient();
  const refreshSeconds = useDashboardPreferencesStore((state) => state.refreshSeconds);
  // The default window keeps the existing keys, so other readers of the overview share this cache entry.
  const baseKey = weeklyPace ? ["dashboard", "overview", timeframe] : ["dashboard", "overview", timeframe, "without-weekly-pace"];
  // Today depends on the viewer's zone, so the zone joins its key; the server derives the date on every fetch.
  const timezone = apiKeyWindow === "today" ? Intl.DateTimeFormat().resolvedOptions().timeZone : undefined;
  const queryKey =
    apiKeyWindow === DEFAULT_API_KEY_USAGE_WINDOW
      ? baseKey
      : timezone
        ? [...baseKey, "api-key-window", apiKeyWindow, timezone]
        : [...baseKey, "api-key-window", apiKeyWindow];
  return useQuery({
    queryKey,
    queryFn: async ({ signal }) => {
      const generation = resetReconciliationGeneration(queryClient);
      return reconcileDashboardQuery(
        queryClient,
        await getDashboardOverview({ timeframe, weeklyPace, apiKeyWindow, timezone }, { signal }),
        generation,
      );
    },
    // Keep the page on screen only while the API key window changes (same timeframe and weekly-pace mode).
    placeholderData: (previousData, previousQuery) => {
      const previousKey = previousQuery?.queryKey;
      if (!previousKey) {
        return undefined;
      }
      // Today keys carry a timezone after the window, so cut at the marker rather than a fixed length.
      const windowAt = previousKey.indexOf("api-key-window");
      const previousBase = windowAt >= 0 ? previousKey.slice(0, windowAt) : previousKey;
      return previousBase.length === baseKey.length && baseKey.every((part, index) => previousBase[index] === part)
        ? previousData
        : undefined;
    },
    refetchInterval: weeklyPace ? refreshSeconds * 1_000 : WITHOUT_WEEKLY_PACE_REFETCH_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  });
}

export function useDashboardProjections(enabled = true) {
  const refreshSeconds = useDashboardPreferencesStore((state) => state.refreshSeconds);
  return useQuery({
    queryKey: ["dashboard", "projections"],
    queryFn: getDashboardProjections,
    enabled,
    refetchInterval: refreshSeconds * 1_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  });
}
