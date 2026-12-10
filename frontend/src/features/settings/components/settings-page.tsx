import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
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
import { QuotaPlannerSection } from "@/features/quota-planner/components/quota-planner-section";
import { buildSettingsUpdateRequest } from "@/features/settings/payload";
import {
  resolveSettingsSection,
  settingsCardAnchorId,
  type SettingsSectionId,
} from "@/features/settings/advanced-settings-deeplink";
import { AccessCard } from "@/features/settings/components/access/access-card";
import { OrganisationSettingsGroup } from "@/features/settings/components/organisation/organisation-group";
import { AppearanceSettings } from "@/features/settings/components/appearance-settings";
import { ConversationArchiveSettings } from "@/features/settings/components/conversation-archive-settings";
import { DataRetentionSettings } from "@/features/settings/components/data-retention-settings";
import { ImportSettings } from "@/features/settings/components/import-settings";
import { ModelCatalogueSettings } from "@/features/settings/components/model-catalogue-settings";
import { ResetCreditSettings } from "@/features/settings/components/reset-credit-settings";
import { ResilienceSettings } from "@/features/settings/components/resilience-settings";
import { SessionBridgeSettings } from "@/features/settings/components/session-bridge-settings";
import { BackgroundJobsSettings } from "@/features/settings/components/background-jobs-settings";
import { RoutingSettings } from "@/features/settings/components/routing-settings";
import { UpstreamTimeoutSettings } from "@/features/settings/components/upstream-timeout-settings";
import { SettingsNav, type SettingsNavItem } from "@/features/settings/components/settings-nav";
import { SettingsSkeleton } from "@/features/settings/components/settings-skeleton";
import { TelemetrySettings } from "@/features/settings/components/telemetry-settings";
import { UpstreamProxySettings } from "@/features/settings/components/upstream-proxy-settings";
import { CacheIsolationProbeSection } from "@/features/cache-probe/components/cache-isolation-probe-section";
import { StickySessionsSection } from "@/features/sticky-sessions/components/sticky-sessions-section";
import { useAuthStore, usePermission } from "@/features/auth/hooks/use-auth";
import { useScrollToAnchor } from "@/features/settings/hooks/use-scroll-to-anchor";
import { useSettings, useUpstreamProxyAdmin } from "@/features/settings/hooks/use-settings";
import type { SettingsUpdateRequest } from "@/features/settings/schemas";
import { getErrorMessageOrNull } from "@/utils/errors";

// Model sources load above the Model catalogue card and would push it away.
const MODEL_CATALOGUE_LAYOUT_QUERY_KEYS = [["model-sources", "list"]] as const;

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
  const authMode = useAuthStore((state) => state.authMode);
  const canWrite = useAuthStore((state) => state.canWrite);
  // Security-bearing controls (API-key auth policy, firewall, proxy endpoints)
  // need `security:write`; an Operator sees them read-only instead of a 403.
  const canWriteSecurity = usePermission("security:write");
  // The probe spends account quota, so it mirrors its backend `ops:write` gate
  // rather than the coarse write alias.
  const canWriteOps = usePermission("ops:write");
  // A fully signed-in account without `write` (a Viewer) still owns its password and two-factor.
  // Any signed-in account reaches its own password/two-factor controls: a
  // reverse-proxy account has no password session and still needs to enrol a
  // second factor, which is how it confirms sensitive changes.
  const personalSignIn = useAuthStore(
    (state) => state.passwordManagementEnabled && (state.passwordSessionActive || state.user !== null),
  );
  // API keys, upstream-proxy administration, and sticky sessions are write-only
  // reads on the backend (403 for guests), so they are not mounted or fetched
  // without write access. `enabled: false` only stops fetching; cached data from
  // an earlier admin session is still returned, so rendering is gated on
  // `canWrite` as well.
  const {
    upstreamProxyQuery,
    createEndpointMutation,
    createPoolMutation,
    addPoolMemberMutation,
    testEndpointMutation,
  } = useUpstreamProxyAdmin({ enabled: canWrite });

  const settings = settingsQuery.data;
  const busy =
    updateSettingsMutation.isPending ||
    createEndpointMutation.isPending ||
    createPoolMutation.isPending ||
    addPoolMemberMutation.isPending ||
    testEndpointMutation.isPending;
  const controlsDisabled = busy || !canWrite;
  const showAccessCard = canWrite || personalSignIn;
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
              <TelemetrySettings disabled={controlsDisabled} />
            </>
          ),
        },
        {
          id: "access",
          group: "basics",
          icon: Users,
          visible: showAccessCard || canWriteSecurity,
          content: (
            <>
              {/* Guest access, password, session and TOTP live inside the Access
                  card. It mounts for `write` holders and for any fully signed-in
                  account (its own password/TOTP); guests never see it. */}
              {showAccessCard ? (
                <AccessCard
                  settings={settings}
                  busy={busy}
                  onSave={handleSave}
                  onRefresh={() => settingsQuery.refetch()}
                />
              ) : null}
              <OrganisationSettingsGroup disabled={controlsDisabled} />
            </>
          ),
        },
        {
          id: "api-keys",
          group: "basics",
          icon: KeySquare,
          visible: canWrite,
          content: (
            <ApiKeysSection
              apiKeyAuthEnabled={settings.apiKeyAuthEnabled}
              hideUpstreamQuotaFromApiKeys={settings.hideUpstreamQuotaFromApiKeys}
              disabled={controlsDisabled}
              policyControlsDisabled={controlsDisabled || !canWriteSecurity}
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
              <SessionBridgeSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
              <BackgroundJobsSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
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
              <FirewallSection disabled={controlsDisabled || !canWriteSecurity} />
              {canWrite && upstreamProxyQuery.data ? (
                <UpstreamProxySettings
                  admin={upstreamProxyQuery.data}
                  busy={controlsDisabled}
                  canCreateEndpoint={canWriteSecurity}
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
              <ModelSourcesSettings disabled={controlsDisabled} />
              <ModelCatalogueSettings disabled={controlsDisabled} />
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
          visible: canWrite || canWriteOps,
          content: (
            <>
              {canWrite ? <StickySessionsSection disabled={controlsDisabled} /> : null}
              {/* Next to sticky sessions: both answer "which account served this, and what did it reuse?" */}
              {canWriteOps ? <CacheIsolationProbeSection disabled={controlsDisabled} /> : null}
            </>
          ),
        },
        {
          id: "data",
          group: "advanced",
          icon: Archive,
          content: (
            <>
              <DataRetentionSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
              <ConversationArchiveSettings settings={settings} busy={controlsDisabled} onSave={handleSave} />
            </>
          ),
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

  const cardAnchorId = settingsCardAnchorId(hash);
  useScrollToAnchor(
    settings ? cardAnchorId : undefined,
    cardAnchorId === "model-catalogue" ? MODEL_CATALOGUE_LAYOUT_QUERY_KEYS : undefined,
  );

  // A hash typed into the address bar makes a history entry without router state,
  // and all of those share one key. Give it its own: the cards remember their tab,
  // open group and scroll position by key.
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
