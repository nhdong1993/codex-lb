import { Suspense, lazy, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {
  Archive,
  CalendarClock,
  Database,
  KeySquare,
  LifeBuoy,
  Network,
  Pin,
  Route,
  Settings,
  SlidersHorizontal,
  Users,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { NavigationType, useLocation, useNavigate, useNavigationType } from "react-router-dom";

import { AlertMessage } from "@/components/alert-message";
import { LoadingOverlay } from "@/components/layout/loading-overlay";
import { Button } from "@/components/ui/button";
import { ApiKeysSection } from "@/features/api-keys/components/api-keys-section";
import { useAccounts } from "@/features/accounts/hooks/use-accounts";
import { FirewallSection } from "@/features/firewall/components/firewall-section";
import { ModelSourcesSettings } from "@/features/model-sources/components/model-sources-settings";
import { useModelSources } from "@/features/model-sources/hooks/use-model-sources";
import { QuotaPlannerSection } from "@/features/quota-planner/components/quota-planner-section";
import { buildSettingsUpdateRequest } from "@/features/settings/payload";
import {
  resolveSettingsSection,
  settingsCardAnchorId,
  type SettingsSectionId,
} from "@/features/settings/advanced-settings-deeplink";
import { AppearanceSettings } from "@/features/settings/components/appearance-settings";
import { ClientAppTagSettings } from "@/features/settings/components/client-app-tag-settings";
import { DataRetentionSettings } from "@/features/settings/components/data-retention-settings";
import { GuestAccessSettings } from "@/features/settings/components/guest-access-settings";
import { ImageDefaultModelSettings } from "@/features/settings/components/image-default-model-settings";
import { ImportSettings } from "@/features/settings/components/import-settings";
import { PasswordSettings } from "@/features/settings/components/password-settings";
import { ResetCreditSettings } from "@/features/settings/components/reset-credit-settings";
import { ResilienceSettings } from "@/features/settings/components/resilience-settings";
import { RoutingSettings } from "@/features/settings/components/routing-settings";
import { SessionSettings } from "@/features/settings/components/session-settings";
import { UpstreamTimeoutSettings } from "@/features/settings/components/upstream-timeout-settings";
import { SettingsNav, type SettingsNavItem } from "@/features/settings/components/settings-nav";
import { SettingsSkeleton } from "@/features/settings/components/settings-skeleton";
import { TelemetrySettings } from "@/features/settings/components/telemetry-settings";
import { UpstreamProxySettings } from "@/features/settings/components/upstream-proxy-settings";
import { StickySessionsSection } from "@/features/sticky-sessions/components/sticky-sessions-section";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import { useScrollToAnchor } from "@/features/settings/hooks/use-scroll-to-anchor";
import { useSettings, useUpstreamProxyAdmin } from "@/features/settings/hooks/use-settings";
import type { SettingsUpdateRequest } from "@/features/settings/schemas";
import { getErrorMessageOrNull } from "@/utils/errors";

const TotpSettings = lazy(() =>
  import("@/features/settings/components/totp-settings").then((m) => ({ default: m.TotpSettings })),
);

type SettingsSection = SettingsNavItem & { visible?: boolean; content: ReactNode };

export function SettingsPage() {
  const { t } = useTranslation();
  const location = useLocation();
  const { search, hash } = location;
  const navigate = useNavigate();
  const navigationType = useNavigationType();
  const requestedId = resolveSettingsSection(search, hash);
  const { settingsQuery, updateSettingsMutation } = useSettings();
  const [initialRetryError, setInitialRetryError] = useState<string | null>(null);
  const { accountsQuery } = useAccounts();
  const { modelSourcesQuery } = useModelSources();
  const authMode = useAuthStore((state) => state.authMode);
  const passwordManagementEnabled = useAuthStore((state) => state.passwordManagementEnabled);
  const passwordSessionActive = useAuthStore((state) => state.passwordSessionActive);
  const canWrite = useAuthStore((state) => state.canWrite);
  const {
    upstreamProxyQuery,
    createEndpointMutation,
    createPoolMutation,
    addPoolMemberMutation,
    testEndpointMutation,
  } = useUpstreamProxyAdmin();

  const settings = settingsQuery.data;
  // A guest's settings have no app tags; load them once the session can write.
  const { refetch: refetchSettings } = settingsQuery;
  const hasGuestSettings = canWrite && settings?.clientAppTags === null;
  useEffect(() => {
    if (hasGuestSettings) {
      // Join a fetch that is already running instead of cancelling it.
      void refetchSettings({ cancelRefetch: false });
    }
  }, [hasGuestSettings, refetchSettings]);
  const busy =
    updateSettingsMutation.isPending ||
    createEndpointMutation.isPending ||
    createPoolMutation.isPending ||
    addPoolMemberMutation.isPending ||
    testEndpointMutation.isPending;
  const controlsDisabled = busy || !canWrite;
  const settingsLoadError = getErrorMessageOrNull(
    settingsQuery.error,
    t("settings.toasts.loadFailed"),
  );
  const displayedSettingsLoadError = settingsLoadError || initialRetryError;
  // With no settings loaded the failed-load branch below owns this message, so
  // the page-level alert would otherwise render it a second time.
  const error =
    (settings ? settingsLoadError : null) ||
    getErrorMessageOrNull(upstreamProxyQuery.error) ||
    getErrorMessageOrNull(updateSettingsMutation.error) ||
    getErrorMessageOrNull(createEndpointMutation.error) ||
    getErrorMessageOrNull(createPoolMutation.error) ||
    getErrorMessageOrNull(addPoolMemberMutation.error) ||
    getErrorMessageOrNull(testEndpointMutation.error);

  const handleSave = async (payload: SettingsUpdateRequest) => {
    await updateSettingsMutation.mutateAsync(payload);
  };

  const sections: SettingsSection[] = settings
    ? [
        {
          id: "general",
          group: "basics",
          icon: SlidersHorizontal,
          content: (
            <>
              <AppearanceSettings />
              <ImportSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
              <ResetCreditSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
              {canWrite && settings.clientAppTags ? (
                <ClientAppTagSettings
                  tags={settings.clientAppTags}
                  busy={controlsDisabled}
                  onSave={(clientAppTags) => handleSave(buildSettingsUpdateRequest(settings, { clientAppTags }))}
                />
              ) : null}
              <TelemetrySettings disabled={controlsDisabled} />
            </>
          ),
        },
        {
          id: "access",
          group: "basics",
          icon: Users,
          visible: canWrite,
          content: (
            <>
              <GuestAccessSettings
                settings={settings}
                busy={busy}
                onSave={handleSave}
                onRefresh={() => settingsQuery.refetch()}
              />
              <PasswordSettings disabled={busy} />
              {passwordManagementEnabled ? (
                <SessionSettings settings={settings} busy={busy} onSave={handleSave} />
              ) : null}
              {passwordManagementEnabled && passwordSessionActive ? (
                <Suspense fallback={null}>
                  <TotpSettings settings={settings} disabled={busy} onSave={handleSave} />
                </Suspense>
              ) : null}
            </>
          ),
        },
        {
          id: "api-keys",
          group: "basics",
          icon: KeySquare,
          content: (
            <ApiKeysSection
              apiKeyAuthEnabled={settings.apiKeyAuthEnabled}
              hideUpstreamQuotaFromApiKeys={settings.hideUpstreamQuotaFromApiKeys}
              disabled={controlsDisabled}
              onApiKeyAuthEnabledChange={(enabled) =>
                void handleSave(buildSettingsUpdateRequest(settings, { apiKeyAuthEnabled: enabled }))
              }
              onHideUpstreamQuotaFromApiKeysChange={(enabled) =>
                void handleSave(buildSettingsUpdateRequest(settings, { hideUpstreamQuotaFromApiKeys: enabled }))
              }
            />
          ),
        },
        {
          id: "routing",
          group: "advanced",
          icon: Route,
          content: (
            <RoutingSettings
              settings={settings}
              accounts={accountsQuery.data ?? []}
              accountsLoading={accountsQuery.isLoading}
              modelSources={modelSourcesQuery.data?.sources ?? []}
              modelSourcesLoading={modelSourcesQuery.isLoading}
              modelSourcesError={modelSourcesQuery.error !== null}
              busy={controlsDisabled}
              onSave={handleSave}
            />
          ),
        },
        {
          id: "reliability",
          group: "advanced",
          icon: LifeBuoy,
          content: (
            <>
              <ResilienceSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
              <UpstreamTimeoutSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
            </>
          ),
        },
        {
          id: "network",
          group: "advanced",
          icon: Network,
          content: (
            <>
              {/* First, so `/firewall` lands on it whatever the other card loads. */}
              <FirewallSection disabled={controlsDisabled} />
              {upstreamProxyQuery.data ? (
                <UpstreamProxySettings
                  admin={upstreamProxyQuery.data}
                  busy={controlsDisabled}
                  onSaveSettings={handleSave}
                  onCreateEndpoint={(payload) => createEndpointMutation.mutateAsync(payload)}
                  onTestEndpoint={(endpointId) => testEndpointMutation.mutateAsync(endpointId)}
                  onCreatePool={(payload) => createPoolMutation.mutateAsync(payload)}
                  onAddPoolMember={(poolId, payload) =>
                    addPoolMemberMutation.mutateAsync({ poolId, payload })
                  }
                />
              ) : null}
            </>
          ),
        },
        {
          id: "models",
          group: "advanced",
          icon: Database,
          content: (
            <>
              <ImageDefaultModelSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
              <ModelSourcesSettings disabled={controlsDisabled} />
            </>
          ),
        },
        {
          id: "quota-planner",
          group: "advanced",
          icon: CalendarClock,
          content: <QuotaPlannerSection disabled={controlsDisabled} />,
        },
        {
          id: "sessions",
          group: "advanced",
          icon: Pin,
          content: <StickySessionsSection disabled={controlsDisabled} />,
        },
        {
          id: "data",
          group: "advanced",
          icon: Archive,
          content: <DataRetentionSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />,
        },
      ]
    : [];
  const visibleSections = sections.filter((section) => section.visible !== false);
  const activeId = visibleSections.some((section) => section.id === requestedId) ? requestedId : "general";

  // A section mounts on its first visit and then only hides, so drafts and
  // operations in flight survive a look at another section.
  const [visited, setVisited] = useState<ReadonlySet<SettingsSectionId>>(new Set());
  if (settings && !visited.has(activeId)) {
    setVisited(new Set(visited).add(activeId));
  }

  useScrollToAnchor(settings ? settingsCardAnchorId(hash) : undefined);

  // A hash typed into the address bar makes a history entry without router state,
  // and all of those share one key. Give it its own: scroll positions are remembered
  // by key.
  useLayoutEffect(() => {
    if (location.key === "default" && window.history.state === null) {
      void navigate(location, { replace: true, state: location.state });
    }
  }, [location, navigate]);

  // The route shell keeps the scroll position on query-only navigation. Reset it
  // here, after the new entry is committed, so Back still finds the old position.
  const previousId = useRef(activeId);
  useLayoutEffect(() => {
    const changed = previousId.current !== activeId;
    previousId.current = activeId;
    if (changed && navigationType === NavigationType.Push && !hash) {
      window.scrollTo({ top: 0, left: 0, behavior: "auto" });
    }
  }, [activeId, hash, navigationType]);

  return (
    <div className="animate-fade-in-up space-y-6">
      {/* Page header */}
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
          <Settings className="h-5 w-5 text-primary" />
          {t("settings.page.title")}
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("settings.page.subtitle")}</p>
      </div>

      {settingsQuery.isPending && !settings && initialRetryError === null ? (
        <SettingsSkeleton />
      ) : !settings ? (
        <div className="space-y-3 rounded-xl border bg-card p-4">
          <div role="alert">
            <AlertMessage variant="error">
              {displayedSettingsLoadError || t("settings.toasts.loadFailed")}
            </AlertMessage>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setInitialRetryError(displayedSettingsLoadError || t("settings.toasts.loadFailed"));
              void settingsQuery.refetch().finally(() => {
                setInitialRetryError(null);
              });
            }}
            disabled={settingsQuery.isFetching || initialRetryError !== null}
          >
            {t("common.actions.retry")}
          </Button>
        </div>
      ) : (
        <>
          {error ? <AlertMessage variant="error">{error}</AlertMessage> : null}
          {!canWrite ? (
            <div className="rounded-lg border border-primary/20 bg-primary/5 px-3 py-2 text-xs font-medium text-foreground">
              {t("settings.page.readOnlyNotice")}
            </div>
          ) : null}

          {authMode === "trusted_header" ? (
            <div className="rounded-lg border border-primary/20 bg-primary/5 px-3 py-2 text-xs font-medium text-foreground">
              {t("settings.page.trustedHeaderNotice")}
            </div>
          ) : null}

          {authMode === "disabled" ? (
            <div className="rounded-lg border border-amber-500/20 bg-amber-500/10 px-3 py-2 text-xs font-medium text-foreground">
              {t("settings.page.disabledNotice")}
            </div>
          ) : null}

          <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[11rem_minmax(0,1fr)] lg:gap-6">
            <SettingsNav items={visibleSections} activeId={activeId} />
            <div>
              {visibleSections
                .filter(({ id }) => visited.has(id))
                .map(({ id, content }) => (
                  <div key={id} hidden={id !== activeId} className="space-y-4">
                    {content}
                  </div>
                ))}
            </div>
          </div>

          <LoadingOverlay visible={!!settings && busy} label={t("settings.page.savingLabel")} />
        </>
      )}
    </div>
  );
}
