import { ArrowLeft, RefreshCw } from "lucide-react";
import { Tabs } from "radix-ui";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import { AlertMessage } from "@/components/alert-message";
import { Button } from "@/components/ui/button";
import { Spinner, SpinnerBlock } from "@/components/ui/spinner";
import { isSignedInAdmin, useAuthStore } from "@/features/auth/hooks/use-auth";
import {
  getAdminKeyDashboardGroup,
  getAdminKeyDashboardOverview,
  getAdminKeyDashboardRequestLogs,
  getAdminKeyDashboardUsageTrend,
} from "@/features/key-dashboard/api";
import { KeyDashboardOverview } from "@/features/key-dashboard/components/key-dashboard-overview";
import { KeyDashboardTabList } from "@/features/key-dashboard/components/key-dashboard-tab-list";
import { KeyGroupPanel } from "@/features/key-dashboard/components/key-group-panel";
import { KeyUsageTrend } from "@/features/key-dashboard/components/key-usage-trend";
import { useVisibleRefresh } from "@/features/key-dashboard/hooks/use-visible-refresh";
import type { KeyDashboardProfile, KeyDashboardRequestLogsResponse, KeyUsage } from "@/features/key-dashboard/schemas";
import { ApiError } from "@/lib/api-client";

const ACCESS_LOST_STATUSES = [401, 403, 404];

export function AdminKeyDashboardPage() {
  const { t } = useTranslation();
  const { keyId = "" } = useParams();
  const initialized = useAuthStore((state) => state.initialized);
  const isAdmin = useAuthStore(isSignedInAdmin);
  if (!initialized) return null;

  return (
    <div className="animate-fade-in-up min-w-0 space-y-6">
      <Button asChild variant="ghost" size="sm">
        <Link to={`/apis?selected=${encodeURIComponent(keyId)}`}>
          <ArrowLeft className="size-4" aria-hidden="true" />
          {t("apis.keyDashboard.back")}
        </Link>
      </Button>
      {isAdmin
        ? <AdminKeyDashboard key={keyId} keyId={keyId} />
        : <AlertMessage variant="error">{t("apis.keyDashboard.adminRequired")}</AlertMessage>}
    </div>
  );
}

type Guard = <T>(request: Promise<T>) => Promise<T>;

/** Latches the first denial, so no retry, late response, or later error can bring the key's data back. */
function AdminKeyDashboard({ keyId }: { keyId: string }) {
  const { t } = useTranslation();
  const [deniedStatus, setDeniedStatus] = useState<number | null>(null);
  const sessionCheckedRef = useRef(false);
  const guard = useCallback<Guard>((request) => request.catch((error: unknown) => {
    if (error instanceof ApiError && ACCESS_LOST_STATUSES.includes(error.status)) {
      setDeniedStatus(error.status);
      // Shows the login screen when the session has ended.
      if (error.status === 401 && !sessionCheckedRef.current) {
        sessionCheckedRef.current = true;
        void useAuthStore.getState().refreshSession().catch(() => undefined);
      }
    }
    throw error;
  }), []);

  if (deniedStatus !== null) {
    return (
      <AlertMessage variant="error">
        {t(deniedStatus === 404 ? "apis.keyDashboard.notFound" : "apis.keyDashboard.adminRequired")}
      </AlertMessage>
    );
  }
  return <AdminKeyDashboardContent keyId={keyId} guard={guard} />;
}

type OverviewData = {
  profile: KeyDashboardProfile;
  usage: KeyUsage;
  logs: KeyDashboardRequestLogsResponse;
  limit: number;
  offset: number;
};

/** Holds the key's data in component state, not the query cache, so it is gone the moment this unmounts. */
function AdminKeyDashboardContent({ keyId, guard }: { keyId: string; guard: Guard }) {
  const { t } = useTranslation();
  const [activeTab, setActiveTab] = useState("overview");
  const [data, setData] = useState<OverviewData | null>(null);
  const [failed, setFailed] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [groupReloadSignal, setGroupReloadSignal] = useState(0);
  const [trendRefreshSignal, setTrendRefreshSignal] = useState(0);
  const [groupRefreshSignal, setGroupRefreshSignal] = useState(0);
  const requestRef = useRef<AbortController | null>(null);
  const limit = data?.limit ?? 25;
  const offset = data?.offset ?? 0;

  // The page changes only once its rows have arrived, so a failed or slow page keeps the current one usable.
  const load = useCallback(async (nextLimit: number, nextOffset: number, keepLogs = false) => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    const { signal } = controller;
    try {
      let pageOffset = nextOffset;
      const [overview, page] = await Promise.all([
        guard(getAdminKeyDashboardOverview(keyId, signal)),
        keepLogs ? null : guard(getAdminKeyDashboardRequestLogs(keyId, nextLimit, nextOffset, signal)),
      ]);
      let logs = page;
      // Retention can delete the rows of a later page.
      if (logs?.requests.length === 0 && nextOffset > 0) {
        pageOffset = 0;
        logs = await guard(getAdminKeyDashboardRequestLogs(keyId, nextLimit, 0, signal));
      }
      if (signal.aborted) return;
      setFailed(false);
      setData((current) => {
        const nextLogs = logs ?? current?.logs;
        return nextLogs ? { ...overview, logs: nextLogs, limit: nextLimit, offset: pageOffset } : current;
      });
    } catch {
      if (!signal.aborted) setFailed(true);
      controller.abort(); // the other request may still be running
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null;
        setIsLoading(false);
      }
    }
  }, [guard, keyId]);

  useEffect(() => {
    const initialLoad = window.setTimeout(() => void load(25, 0), 0);
    return () => {
      window.clearTimeout(initialLoad);
      requestRef.current?.abort();
    };
  }, [load]);

  const refreshActiveTab = useCallback(() => {
    if (activeTab === "group") setGroupReloadSignal((value) => value + 1);
    // A later log page must not shift under the reader.
    else if (!requestRef.current) void load(limit, offset, offset > 0);
  }, [activeTab, limit, load, offset]);
  useVisibleRefresh(refreshActiveTab, true);

  const loadGroup = useCallback(
    (signal: AbortSignal) => guard(getAdminKeyDashboardGroup(keyId, signal)),
    [guard, keyId],
  );

  const loadTrend = useCallback(
    (signal: AbortSignal) => guard(getAdminKeyDashboardUsageTrend(keyId, signal)),
    [guard, keyId],
  );

  const showsLoading = isLoading && activeTab === "overview";

  const showPage = (nextLimit: number, nextOffset: number) => {
    setIsLoading(true);
    void load(nextLimit, nextOffset);
  };

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">{t("keyDashboard.title")}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("keyDashboard.description")}</p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={showsLoading}
          onClick={() => {
            if (activeTab === "group") {
              setGroupRefreshSignal((value) => value + 1);
              return;
            }
            showPage(limit, offset);
            setTrendRefreshSignal((value) => value + 1);
          }}
        >
          {showsLoading ? <Spinner size="sm" /> : <RefreshCw className="size-4" aria-hidden="true" />}
          {t("keyDashboard.refresh")}
        </Button>
      </div>
      <Tabs.Root value={activeTab} onValueChange={setActiveTab} className="space-y-6">
        <KeyDashboardTabList tabs={["overview", "group"]} />
        <Tabs.Content value="overview" className="space-y-8 outline-none focus-visible:ring-2 focus-visible:ring-ring">
          {failed ? <AlertMessage variant="error">{t("keyDashboard.errors.loadFailed")}</AlertMessage> : null}
          {data ? (
            <KeyDashboardOverview
              profile={data.profile}
              usage={data.usage}
              usageTrend={<KeyUsageTrend loadTrend={loadTrend} refreshSignal={trendRefreshSignal} />}
              logs={data.logs}
              limit={limit}
              offset={offset}
              onPageChange={showPage}
            />
          ) : failed ? null : <SpinnerBlock />}
        </Tabs.Content>
        <Tabs.Content value="group" className="min-w-0 outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <KeyGroupPanel loadGroup={loadGroup} reloadSignal={groupReloadSignal} refreshSignal={groupRefreshSignal} adminView />
        </Tabs.Content>
      </Tabs.Root>
    </>
  );
}
