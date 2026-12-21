import {
  hashKey,
  type QueryClient,
  type QueryKey,
  type QueryObserverResult,
  type RefetchOptions,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useCallback, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";

import { dashboardAccessFingerprint, useAuthStore } from "@/features/auth/hooks/use-auth";
import { getDashboardOverview, getDashboardProjections } from "@/features/dashboard/api";
import {
  DEFAULT_API_KEY_USAGE_WINDOW,
  DEFAULT_OVERVIEW_TIMEFRAME,
  type ApiKeyUsageWindow,
  type DashboardOverview,
  type DashboardProjections,
  type OverviewTimeframe,
} from "@/features/dashboard/schemas";
import { useDashboardPreferencesStore } from "@/hooks/use-dashboard-preferences";
import { ApiError } from "@/lib/api-client";

// Without the weekly pace card the response carries account usage, which the server refreshes every 60 s.
const WITHOUT_WEEKLY_PACE_REFETCH_MS = 60_000;

type GenerationTagged<T> = {
  readonly __dashboardGen: number;
  readonly payload: T;
};

export type DashboardQueryResult<T> = {
  data: T | undefined;
  error: Error | null;
  failureReason: Error | null;
  status: "pending" | "error" | "success";
  fetchStatus: "fetching" | "paused" | "idle";
  isPending: boolean;
  isLoading: boolean;
  isSuccess: boolean;
  isError: boolean;
  isFetching: boolean;
  isPaused: boolean;
  isRefetching: boolean;
  isPlaceholderData: boolean;
  isStale: boolean;
  refetch: (options?: RefetchOptions) => Promise<DashboardQueryResult<T>>;
};

type DeniedScopeState = {
  generation: number;
  error: Error | null;
  activeDenial: boolean;
};

type DeniedScopeTracker = {
  scopes: Map<string, DeniedScopeState>;
  listeners: Set<() => void>;
};

const DEFAULT_DENIED_SCOPE_STATE: DeniedScopeState = {
  generation: 0,
  error: null,
  activeDenial: false,
};

const deniedTrackersByClient = new WeakMap<QueryClient, DeniedScopeTracker>();

function tagWithGeneration<T>(payload: T, generation: number): GenerationTagged<T> {
  return { __dashboardGen: generation, payload };
}

function isGenerationTagged<T>(value: unknown): value is GenerationTagged<T> {
  return (
    typeof value === "object" &&
    value !== null &&
    "__dashboardGen" in value &&
    "payload" in value
  );
}

function unwrapGeneration<T>(value: unknown): { generation: number; payload: T } | null {
  if (value === undefined) {
    return null;
  }
  if (isGenerationTagged<T>(value)) {
    return { generation: value.__dashboardGen, payload: value.payload };
  }
  // Support direct `setQueryData` fixtures that store a plain payload in generation 0.
  return { generation: 0, payload: value as T };
}

function getDeniedTracker(client: QueryClient): DeniedScopeTracker {
  let tracker = deniedTrackersByClient.get(client);
  if (!tracker) {
    tracker = { scopes: new Map(), listeners: new Set() };
    deniedTrackersByClient.set(client, tracker);
  }
  return tracker;
}

function notifyDeniedListeners(tracker: DeniedScopeTracker): void {
  for (const listener of tracker.listeners) {
    listener();
  }
}

function getScopeState(client: QueryClient, accessScopeKey: string): DeniedScopeState {
  return deniedTrackersByClient.get(client)?.scopes.get(accessScopeKey) ?? DEFAULT_DENIED_SCOPE_STATE;
}

function getScopeDenialGeneration(client: QueryClient, accessScopeKey: string): number {
  return getScopeState(client, accessScopeKey).generation;
}

export function isDashboardAuthDenial(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 401 || error.status === 403 || error.code === "permission_required")
  );
}

export function getDeniedOverviewError(client: QueryClient, accessScopeKey: string): Error | null {
  const state = getScopeState(client, accessScopeKey);
  return state.activeDenial ? state.error : null;
}

export function isOverviewScopeDenied(client: QueryClient, accessScopeKey: string): boolean {
  return getScopeState(client, accessScopeKey).activeDenial;
}

function useOverviewDenialState(client: QueryClient, accessScopeKey: string): DeniedScopeState {
  const subscribe = useCallback(
    (onStoreChange: () => void) => {
      const tracker = getDeniedTracker(client);
      tracker.listeners.add(onStoreChange);
      return () => {
        tracker.listeners.delete(onStoreChange);
      };
    },
    [client],
  );
  const getSnapshot = useCallback(
    () => getScopeState(client, accessScopeKey),
    [client, accessScopeKey],
  );
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}

/**
 * Reactively observes the current denial generation for `accessScopeKey` on
 * `client` so consumers can drop any retained pre-denial component state.
 */
export function useOverviewDenialGeneration(client: QueryClient, accessScopeKey: string): number {
  return useOverviewDenialState(client, accessScopeKey).generation;
}

export function clearDeniedOverviewScopes(client: QueryClient): void {
  const tracker = deniedTrackersByClient.get(client);
  if (!tracker || tracker.scopes.size === 0) {
    return;
  }
  tracker.scopes.clear();
  notifyDeniedListeners(tracker);
}

function recordOverviewAuthDenial(client: QueryClient, accessScopeKey: string, error: Error): void {
  const tracker = getDeniedTracker(client);
  const prev = tracker.scopes.get(accessScopeKey);
  const alreadyDenied = prev?.activeDenial === true;
  tracker.scopes.set(accessScopeKey, {
    generation: (prev?.generation ?? 0) + 1,
    error,
    activeDenial: true,
  });
  notifyDeniedListeners(tracker);

  // Evict inactive cached dashboard windows and mark active sibling entries stale
  // without spawning a refetch loop on the denied scope.
  client.removeQueries({
    queryKey: ["dashboard"],
    predicate: (query) => query.state.status === "success" && query.getObserversCount() === 0,
  });
  void client.invalidateQueries({
    queryKey: ["dashboard"],
    refetchType: "none",
  });

  if (!alreadyDenied) {
    void useAuthStore
      .getState()
      .refreshSession()
      .catch(() => undefined);
  }
}

function clearActiveDenialSilently(client: QueryClient, accessScopeKey: string): void {
  const tracker = deniedTrackersByClient.get(client);
  const prev = tracker?.scopes.get(accessScopeKey);
  if (!tracker || !prev || !prev.activeDenial) {
    return;
  }
  // Update `activeDenial` without calling `notifyDeniedListeners`: the recovering
  // query's own atomic commit with `{ __dashboardGen: currentGen, payload }` renders
  // once with the replacement payload, preventing any intermediate commit from
  // exposing pre-denial cached data (ISSUE-16). Keep `generation` and `error` so
  // un-refreshed siblings holding older-generation payloads remain masked.
  tracker.scopes.set(accessScopeKey, {
    generation: prev.generation,
    error: prev.error,
    activeDenial: false,
  });
}

function shouldRetryDashboardQuery(
  defaultRetry: unknown,
  failureCount: number,
  error: unknown,
): boolean {
  if (isDashboardAuthDenial(error)) {
    return false;
  }
  if (typeof defaultRetry === "function") {
    return Boolean((defaultRetry as (count: number, err: unknown) => boolean)(failureCount, error));
  }
  if (typeof defaultRetry === "boolean") {
    return defaultRetry;
  }
  const maxRetries = typeof defaultRetry === "number" ? defaultRetry : 3;
  return failureCount < maxRetries;
}

type ActiveQueryBinding = {
  accessScopeKey: string;
  queryHash: string;
  mounted: boolean;
};

function hasActiveDashboardRefresh(raw: {
  isFetching: boolean;
  isPaused: boolean;
  failureReason: Error | null;
}): boolean {
  return (raw.isFetching || raw.isPaused) && !isDashboardAuthDenial(raw.failureReason);
}

function isCurrentDashboardAuthError(raw: {
  error: Error | null;
  failureReason: Error | null;
  isFetching: boolean;
  isPaused: boolean;
}): boolean {
  return (
    isDashboardAuthDenial(raw.failureReason) ||
    (isDashboardAuthDenial(raw.error) && !hasActiveDashboardRefresh(raw))
  );
}

function createDiscardedRefetchResult<T>(
  refetch: (options?: RefetchOptions) => Promise<DashboardQueryResult<T>>,
): DashboardQueryResult<T> {
  return {
    data: undefined,
    error: null,
    failureReason: null,
    status: "pending",
    fetchStatus: "idle",
    isPending: true,
    isLoading: false,
    isSuccess: false,
    isError: false,
    isFetching: false,
    isPaused: false,
    isRefetching: false,
    isPlaceholderData: false,
    isStale: true,
    refetch,
  };
}

function projectDashboardQueryResult<T>(
  raw: QueryObserverResult<GenerationTagged<T> | T, Error>,
  denialState: DeniedScopeState,
  validLastAuthorized: T | null,
  refetch: (options?: RefetchOptions) => Promise<DashboardQueryResult<T>>,
): DashboardQueryResult<T> {
  const unwrapped = unwrapGeneration<T>(raw.data);
  const hasCurrentGenData = unwrapped !== null && unwrapped.generation >= denialState.generation;
  const hasPreDenialData = unwrapped !== null && unwrapped.generation < denialState.generation;
  const hasActiveRefresh = hasActiveDashboardRefresh(raw);
  const isCurrentAuthError = isCurrentDashboardAuthError(raw);
  const hasHistoricalAuthError =
    !denialState.activeDenial && isDashboardAuthDenial(raw.error) && hasActiveRefresh;
  const needsAuthorizedPlaceholder =
    hasPreDenialData || hasHistoricalAuthError || (unwrapped === null && raw.status === "pending");

  // 1. Active denial (without current-gen recovery data) or active auth denial on this query.
  if ((!hasCurrentGenData && denialState.activeDenial) || isCurrentAuthError) {
    const effectiveError =
      (isDashboardAuthDenial(raw.error) ? raw.error : null) ??
      denialState.error ??
      raw.error ??
      (raw.failureReason instanceof Error ? raw.failureReason : null);
    return {
      data: undefined,
      error: effectiveError,
      failureReason: raw.failureReason,
      status: "error",
      fetchStatus: raw.fetchStatus,
      isPending: false,
      isLoading: false,
      isSuccess: false,
      isError: true,
      isFetching: raw.isFetching,
      isPaused: raw.isPaused,
      isRefetching: raw.isRefetching,
      isPlaceholderData: false,
      isStale: raw.isStale,
      refetch,
    };
  }

  // 2. Post-recovery or repeated window transition into a destination holding pre-denial data,
  // a historical pre-recovery auth error, or no data yet while fetching or paused offline (ISSUE-17).
  if (!denialState.activeDenial && hasActiveRefresh && needsAuthorizedPlaceholder) {
    if (validLastAuthorized !== null) {
      return {
        data: validLastAuthorized,
        error: null,
        failureReason: null,
        status: "success",
        fetchStatus: raw.fetchStatus,
        isPending: false,
        isLoading: false,
        isSuccess: true,
        isError: false,
        isFetching: raw.isFetching,
        isPaused: raw.isPaused,
        isRefetching: raw.isFetching,
        isPlaceholderData: true,
        isStale: raw.isStale,
        refetch,
      };
    }
    return {
      data: undefined,
      error: null,
      failureReason: null,
      status: "pending",
      fetchStatus: raw.fetchStatus,
      isPending: true,
      isLoading: raw.isFetching,
      isSuccess: false,
      isError: false,
      isFetching: raw.isFetching,
      isPaused: raw.isPaused,
      isRefetching: false,
      isPlaceholderData: false,
      isStale: raw.isStale,
      refetch,
    };
  }

  // 3. Idle or non-auth-errored pre-denial cache entry: keep pre-denial data hidden (ISSUE-14)
  // while surfacing any current non-auth error instead of masking it behind an older denial.
  if (hasPreDenialData) {
    const effectiveError =
      (raw.error && !isDashboardAuthDenial(raw.error) ? raw.error : null) ??
      denialState.error ??
      raw.error ??
      (raw.failureReason instanceof Error ? raw.failureReason : null);
    return {
      data: undefined,
      error: effectiveError,
      failureReason: raw.failureReason,
      status: "error",
      fetchStatus: raw.fetchStatus,
      isPending: false,
      isLoading: false,
      isSuccess: false,
      isError: true,
      isFetching: raw.isFetching,
      isPaused: raw.isPaused,
      isRefetching: raw.isRefetching,
      isPlaceholderData: false,
      isStale: raw.isStale,
      refetch,
    };
  }

  return {
    data: unwrapped?.payload,
    error: raw.error,
    failureReason: raw.failureReason,
    status: raw.status,
    fetchStatus: raw.fetchStatus,
    isPending: raw.isPending,
    isLoading: raw.isLoading,
    isSuccess: raw.isSuccess,
    isError: raw.isError,
    isFetching: raw.isFetching,
    isPaused: raw.isPaused,
    isRefetching: raw.isRefetching,
    isPlaceholderData: raw.isPlaceholderData,
    isStale: raw.isStale,
    refetch,
  };
}

function useBoundDashboardRefetch<T>(
  rawRefetch: (options?: RefetchOptions) => Promise<QueryObserverResult<GenerationTagged<T> | T, Error>>,
  queryClient: QueryClient,
  accessScopeKey: string,
  expectedQueryHash: string,
): (options?: RefetchOptions) => Promise<DashboardQueryResult<T>> {
  const activeBindingRef = useRef<ActiveQueryBinding>({
    accessScopeKey,
    queryHash: expectedQueryHash,
    mounted: true,
  });
  useLayoutEffect(() => {
    activeBindingRef.current = {
      accessScopeKey,
      queryHash: expectedQueryHash,
      mounted: true,
    };
    return () => {
      activeBindingRef.current = { ...activeBindingRef.current, mounted: false };
    };
  }, [accessScopeKey, expectedQueryHash]);

  return useCallback(
    async function boundRefetch(options?: RefetchOptions): Promise<DashboardQueryResult<T>> {
      const isBindingCurrent = (): boolean =>
        activeBindingRef.current.mounted &&
        activeBindingRef.current.accessScopeKey === accessScopeKey &&
        activeBindingRef.current.queryHash === expectedQueryHash &&
        dashboardAccessFingerprint(useAuthStore.getState()) === accessScopeKey;

      if (!isBindingCurrent()) {
        return createDiscardedRefetchResult(boundRefetch);
      }
      const startedEntry = queryClient.getQueryCache().get(expectedQueryHash);
      const refetched = await rawRefetch(options);
      const liveEntry = queryClient.getQueryCache().get(expectedQueryHash);
      if (
        !isBindingCurrent() ||
        liveEntry === undefined ||
        liveEntry.getObserversCount() === 0 ||
        (startedEntry !== undefined && liveEntry !== startedEntry)
      ) {
        return createDiscardedRefetchResult(boundRefetch);
      }
      return projectDashboardQueryResult(
        refetched,
        getScopeState(queryClient, accessScopeKey),
        null,
        boundRefetch,
      );
    },
    [accessScopeKey, expectedQueryHash, queryClient, rawRefetch],
  );
}

export function useDashboard(
  timeframe: OverviewTimeframe = DEFAULT_OVERVIEW_TIMEFRAME,
  {
    weeklyPace = true,
    apiKeyWindow = DEFAULT_API_KEY_USAGE_WINDOW,
  }: { weeklyPace?: boolean; apiKeyWindow?: ApiKeyUsageWindow } = {},
): DashboardQueryResult<DashboardOverview> {
  const queryClient = useQueryClient();
  const refreshSeconds = useDashboardPreferencesStore((state) => state.refreshSeconds);
  const accessScopeKey = useAuthStore(dashboardAccessFingerprint);
  const denialState = useOverviewDenialState(queryClient, accessScopeKey);
  const modeKey = weeklyPace ? "with-weekly-pace" : "without-weekly-pace";
  // Today depends on the viewer's zone, so the zone joins its key; the server derives the date on every fetch.
  const timezone = apiKeyWindow === "today" ? Intl.DateTimeFormat().resolvedOptions().timeZone : undefined;
  const queryKey: QueryKey =
    apiKeyWindow === DEFAULT_API_KEY_USAGE_WINDOW
      ? ["dashboard", "overview", timeframe, modeKey, accessScopeKey]
      : timezone
        ? ["dashboard", "overview", timeframe, modeKey, accessScopeKey, apiKeyWindow, timezone]
        : ["dashboard", "overview", timeframe, modeKey, accessScopeKey, apiKeyWindow];
  const queryHash = hashKey(queryKey);
  const defaultRetry = queryClient.getDefaultOptions().queries?.retry;
  const query = useQuery<GenerationTagged<DashboardOverview> | DashboardOverview, Error>({
    queryKey,
    queryFn: async ({ signal }) => {
      const startDenialGen = getScopeDenialGeneration(queryClient, accessScopeKey);
      try {
        const data = await getDashboardOverview({ timeframe, weeklyPace, apiKeyWindow, timezone }, { signal });
        const currentDenialGen = getScopeDenialGeneration(queryClient, accessScopeKey);
        if (currentDenialGen !== startDenialGen) {
          // Response reflects pre-denial authorization; never accept or populate cache with it.
          throw (
            getScopeState(queryClient, accessScopeKey).error ??
            new ApiError({
              status: 403,
              code: "permission_required",
              message: "Authorization revoked while request was in flight",
            })
          );
        }
        clearActiveDenialSilently(queryClient, accessScopeKey);
        return tagWithGeneration(data, currentDenialGen);
      } catch (error) {
        if (
          isDashboardAuthDenial(error) &&
          error instanceof Error &&
          getScopeDenialGeneration(queryClient, accessScopeKey) === startDenialGen
        ) {
          recordOverviewAuthDenial(queryClient, accessScopeKey, error);
        }
        throw error;
      }
    },
    retry: (failureCount, error) => shouldRetryDashboardQuery(defaultRetry, failureCount, error),
    placeholderData: (previousData, previousQuery) => {
      const state = getScopeState(queryClient, accessScopeKey);
      const unwrapped = unwrapGeneration<DashboardOverview>(previousData);
      if (state.activeDenial || !unwrapped || unwrapped.generation < state.generation) {
        return undefined;
      }
      const prevKey = previousQuery?.queryKey;
      if (
        prevKey &&
        prevKey[0] === "dashboard" &&
        prevKey[1] === "overview" &&
        prevKey[2] === timeframe &&
        prevKey[3] === modeKey &&
        prevKey[4] === accessScopeKey
      ) {
        return previousData;
      }
      return undefined;
    },
    refetchInterval: weeklyPace ? refreshSeconds * 1_000 : WITHOUT_WEEKLY_PACE_REFETCH_MS,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  });

  const authorizedScopeKey = `${timeframe}|${modeKey}|${accessScopeKey}|gen:${denialState.generation}`;
  const [lastAuthorized, setLastAuthorized] = useState<{
    scopeKey: string;
    payload: DashboardOverview;
  } | null>(null);
  const unwrapped = unwrapGeneration<DashboardOverview>(query.data);
  const hasCurrentGenData = unwrapped !== null && unwrapped.generation >= denialState.generation;
  const isCurrentAuthError = isCurrentDashboardAuthError(query);

  if (hasCurrentGenData && !query.isPlaceholderData && !denialState.activeDenial && !isCurrentAuthError) {
    if (lastAuthorized?.scopeKey !== authorizedScopeKey || lastAuthorized.payload !== unwrapped.payload) {
      setLastAuthorized({ scopeKey: authorizedScopeKey, payload: unwrapped.payload });
    }
  } else if (
    lastAuthorized !== null &&
    (denialState.activeDenial || isCurrentAuthError || lastAuthorized.scopeKey !== authorizedScopeKey)
  ) {
    setLastAuthorized(null);
  }

  const validLastAuthorized =
    !denialState.activeDenial && !isCurrentAuthError && lastAuthorized?.scopeKey === authorizedScopeKey
      ? lastAuthorized.payload
      : null;

  const refetch = useBoundDashboardRefetch(query.refetch, queryClient, accessScopeKey, queryHash);

  return projectDashboardQueryResult(query, denialState, validLastAuthorized, refetch);
}

export function useDashboardProjections(enabled = true): DashboardQueryResult<DashboardProjections> {
  const queryClient = useQueryClient();
  const refreshSeconds = useDashboardPreferencesStore((state) => state.refreshSeconds);
  const accessScopeKey = useAuthStore(dashboardAccessFingerprint);
  const denialState = useOverviewDenialState(queryClient, accessScopeKey);
  const queryKey: QueryKey = ["dashboard", "projections", accessScopeKey];
  const queryHash = hashKey(queryKey);
  const defaultRetry = queryClient.getDefaultOptions().queries?.retry;
  const query = useQuery<GenerationTagged<DashboardProjections> | DashboardProjections, Error>({
    queryKey,
    queryFn: async ({ signal }) => {
      const startDenialGen = getScopeDenialGeneration(queryClient, accessScopeKey);
      try {
        const data = await getDashboardProjections({ signal });
        const currentDenialGen = getScopeDenialGeneration(queryClient, accessScopeKey);
        if (currentDenialGen !== startDenialGen) {
          throw (
            getScopeState(queryClient, accessScopeKey).error ??
            new ApiError({
              status: 403,
              code: "permission_required",
              message: "Authorization revoked while request was in flight",
            })
          );
        }
        return tagWithGeneration(data, currentDenialGen);
      } catch (error) {
        if (
          isDashboardAuthDenial(error) &&
          error instanceof Error &&
          getScopeDenialGeneration(queryClient, accessScopeKey) === startDenialGen
        ) {
          recordOverviewAuthDenial(queryClient, accessScopeKey, error);
        }
        throw error;
      }
    },
    retry: (failureCount, error) => shouldRetryDashboardQuery(defaultRetry, failureCount, error),
    enabled: enabled && !denialState.activeDenial,
    refetchInterval: refreshSeconds * 1_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  });

  const refetch = useBoundDashboardRefetch(query.refetch, queryClient, accessScopeKey, queryHash);

  return projectDashboardQueryResult(query, denialState, null, refetch);
}
