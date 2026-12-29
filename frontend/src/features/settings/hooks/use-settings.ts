import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { ApiError } from "@/lib/api-client";
import {
  addUpstreamProxyPoolMember,
  createUpstreamProxyEndpoint,
  createUpstreamProxyPool,
  getSettings,
  getSubscriptionOverflowPreflight,
  getTelemetryConsent,
  getUpstreamProxyAdmin,
  putAccountProxyBinding,
  testUpstreamProxyEndpoint,
  updateSettings,
  updateTelemetryConsent,
} from "@/features/settings/api";
import type { DashboardSettings, SettingsUpdateRequest } from "@/features/settings/schemas";
import type {
  AccountProxyBindingRequest,
  TelemetryConsentUpdateRequest,
  UpstreamProxyEndpointCreateRequest,
  UpstreamProxyPoolCreateRequest,
  UpstreamProxyPoolMemberRequest,
} from "@/features/settings/schemas";

/** A PUT carried `imagesDefaultModel` but the replica that answered predates it (HA rollout). */
class SettingNotSupportedError extends Error {}

export function useSettings() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const { data, error, isFetching, isLoading, isPending, isSuccess, refetch } = useQuery({
    queryKey: ["settings", "detail"],
    queryFn: getSettings,
  });
  const settingsQuery = { data, error, isFetching, isLoading, isPending, isSuccess, refetch };

  const updateSettingsMutation = useMutation({
    mutationFn: async (payload: SettingsUpdateRequest) => {
      const saved = await updateSettings(payload);
      if (payload.imagesDefaultModel !== undefined && saved.imagesDefaultModel === undefined) {
        throw new SettingNotSupportedError(t("settings.imageDefaultModel.notSupported"));
      }
      return saved;
    },
    onSuccess: async (saved, payload) => {
      toast.success(t("settings.toasts.saved"));
      // The PUT response is authoritative: keep it if the refetch below fails, unless a newer version is cached.
      queryClient.setQueryData<DashboardSettings>(["settings", "detail"], (current) =>
        current && (current.version ?? 0) > (saved.version ?? 0) ? current : saved,
      );
      if (payload.clientAppTags) {
        void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      }
      // Keep controls busy until saves can use the refreshed policy and version.
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["settings", "detail"] }),
        queryClient.invalidateQueries({ queryKey: ["settings", "upstream-proxy"] }),
        queryClient.invalidateQueries({ queryKey: ["settings", "subscription-overflow-preflight"] }),
      ]);
    },
    onError: async (error: Error) => {
      if (error instanceof ApiError && error.code === "subscription_overflow_source_invalid") {
        toast.error(t("settings.routing.subscriptionOverflow.errors.sourceInvalid"));
      } else {
        toast.error(error.message || t("settings.toasts.saveFailed"));
      }
      if (error instanceof SettingNotSupportedError || (error instanceof ApiError && error.code === "settings_conflict")) {
        // Another writer committed since this form was loaded; refetch so the
        // next save carries the fresh expectedVersion.
        await queryClient.invalidateQueries({ queryKey: ["settings", "detail"] });
      }
    },
  });

  return {
    settingsQuery,
    updateSettingsMutation,
  };
}

// Read-only readiness report for a designated (or about-to-be designated)
// subscription-overflow source; idle until a source id is known.
export function useSubscriptionOverflowPreflight(sourceId: string | null) {
  const { data, error, isFetching, isLoading, isPending, isSuccess, refetch } = useQuery({
    queryKey: ["settings", "subscription-overflow-preflight", sourceId],
    queryFn: () => getSubscriptionOverflowPreflight(sourceId ?? ""),
    enabled: sourceId !== null,
  });
  return {
    preflightQuery: { data, error, isFetching, isLoading, isPending, isSuccess, refetch },
  };
}

export function useTelemetryConsent(options?: { enabled?: boolean }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const { data, error, isFetching, isLoading, isPending, isSuccess, refetch } = useQuery({
    queryKey: ["settings", "telemetry"],
    queryFn: () => getTelemetryConsent(),
    enabled: options?.enabled ?? true,
  });
  const telemetryConsentQuery = { data, error, isFetching, isLoading, isPending, isSuccess, refetch };

  const updateTelemetryConsentMutation = useMutation({
    mutationFn: (payload: TelemetryConsentUpdateRequest) => updateTelemetryConsent(payload),
    onSuccess: () => {
      toast.success(t("settings.telemetry.toasts.saved"));
      void queryClient.invalidateQueries({ queryKey: ["settings", "telemetry"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("settings.telemetry.toasts.saveFailed"));
    },
  });

  return {
    telemetryConsentQuery,
    updateTelemetryConsentMutation,
  };
}

// On-demand snapshot preview for the settings "View collected data" dialog.
// The snapshot build is expensive, so the query stays idle until `enabled`
// flips true (the dialog opens); consent mutations invalidate it via the
// ["settings", "telemetry"] key prefix.
export function useTelemetryPreview(enabled: boolean) {
  const { data, error, isFetching, isLoading, isPending, isSuccess, refetch } = useQuery({
    queryKey: ["settings", "telemetry", "preview"],
    queryFn: () => getTelemetryConsent({ includePreview: true }),
    enabled,
  });
  return {
    telemetryPreviewQuery: { data, error, isFetching, isLoading, isPending, isSuccess, refetch },
  };
}

export function useUpstreamProxyAdmin() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const {
    data: upstreamProxyData,
    error: upstreamProxyError,
    isFetching: upstreamProxyIsFetching,
    isLoading: upstreamProxyIsLoading,
    isPending: upstreamProxyIsPending,
    isSuccess: upstreamProxyIsSuccess,
    refetch: refetchUpstreamProxy,
  } = useQuery({
    queryKey: ["settings", "upstream-proxy"],
    queryFn: getUpstreamProxyAdmin,
  });
  const upstreamProxyQuery = {
    data: upstreamProxyData,
    error: upstreamProxyError,
    isFetching: upstreamProxyIsFetching,
    isLoading: upstreamProxyIsLoading,
    isPending: upstreamProxyIsPending,
    isSuccess: upstreamProxyIsSuccess,
    refetch: refetchUpstreamProxy,
  };

  const createEndpointMutation = useMutation({
    mutationFn: (payload: UpstreamProxyEndpointCreateRequest) => createUpstreamProxyEndpoint(payload),
    onSuccess: () => {
      toast.success(t("upstreamProxy.toasts.endpointCreated"));
      void queryClient.invalidateQueries({ queryKey: ["settings", "upstream-proxy"] });
      void queryClient.invalidateQueries({ queryKey: ["settings", "detail"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("upstreamProxy.toasts.endpointCreateFailed"));
    },
  });

  const createPoolMutation = useMutation({
    mutationFn: (payload: UpstreamProxyPoolCreateRequest) => createUpstreamProxyPool(payload),
    onSuccess: () => {
      toast.success(t("upstreamProxy.toasts.poolCreated"));
      void queryClient.invalidateQueries({ queryKey: ["settings", "upstream-proxy"] });
      void queryClient.invalidateQueries({ queryKey: ["settings", "detail"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("upstreamProxy.toasts.poolCreateFailed"));
    },
  });

  const addPoolMemberMutation = useMutation({
    mutationFn: ({ poolId, payload }: { poolId: string; payload: UpstreamProxyPoolMemberRequest }) =>
      addUpstreamProxyPoolMember(poolId, payload),
    onSuccess: () => {
      toast.success(t("upstreamProxy.toasts.memberAdded"));
      void queryClient.invalidateQueries({ queryKey: ["settings", "upstream-proxy"] });
      void queryClient.invalidateQueries({ queryKey: ["settings", "detail"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("upstreamProxy.toasts.poolUpdateFailed"));
    },
  });

  const testEndpointMutation = useMutation({
    mutationFn: (endpointId: string) => testUpstreamProxyEndpoint(endpointId),
    onSuccess: (result) => {
      if (result.ok) {
        toast.success(t("upstreamProxy.toasts.endpointReachable"));
      } else {
        toast.error(result.error || t("upstreamProxy.toasts.endpointTestFailed"));
      }
    },
    onError: (error: Error) => {
      toast.error(error.message || t("upstreamProxy.toasts.endpointTestFailed"));
    },
  });

  const accountBindingMutation = useMutation({
    mutationFn: ({ accountId, payload }: { accountId: string; payload: AccountProxyBindingRequest }) =>
      putAccountProxyBinding(accountId, payload),
    onSuccess: () => {
      toast.success(t("upstreamProxy.toasts.accountBindingSaved"));
      void queryClient.invalidateQueries({ queryKey: ["settings", "upstream-proxy"] });
      void queryClient.invalidateQueries({ queryKey: ["settings", "detail"] });
    },
    onError: (error: Error) => {
      toast.error(error.message || t("upstreamProxy.toasts.accountBindingFailed"));
    },
  });

  return {
    upstreamProxyQuery,
    createEndpointMutation,
    createPoolMutation,
    addPoolMemberMutation,
    testEndpointMutation,
    accountBindingMutation,
  };
}
