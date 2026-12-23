import { Activity, Coins, Database, DollarSign, KeyRound, LogOut, Moon, RefreshCw, Sun } from "lucide-react";
import { Tabs } from "radix-ui";
import { type FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { AlertMessage } from "@/components/alert-message";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner, SpinnerBlock } from "@/components/ui/spinner";
import { RecentRequestsTable } from "@/features/dashboard/components/recent-requests-table";
import { StatsGrid } from "@/features/dashboard/components/stats-grid";
import type { RequestLogColumnWidths } from "@/features/dashboard/request-log-columns";
import type { DashboardStat } from "@/features/dashboard/utils";
import { getKeyDashboardData } from "@/features/key-dashboard/api";
import { KeyProfileCard } from "@/features/key-dashboard/components/key-profile-card";
import { KeyGroupPanel } from "@/features/key-dashboard/components/key-group-panel";
import { KeyInstallPanel } from "@/features/key-dashboard/components/key-install-panel";
import {
  toDashboardRequestLog,
  type KeyDashboardProfile,
  type KeyDashboardRequestLogsResponse,
  type KeyUsage,
} from "@/features/key-dashboard/schemas";
import {
  forgetRememberedApiKey,
  getRememberedApiKey,
  rememberApiKey,
} from "@/features/key-dashboard/storage";
import { useThemeStore } from "@/hooks/use-theme";
import { ApiError } from "@/lib/api-client";
import { formatCompactNumber, formatCurrency } from "@/utils/formatters";

const LANGUAGES = [
  { value: "vi", short: "VI", name: "Tiếng Việt" },
  { value: "en", short: "EN", name: "English" },
] as const;
const DEFAULT_LIMIT = 25;
const AUTO_REFRESH_MS = 30_000;
const SAFE_COLUMNS = ["time", "app", "model", "effort", "transport", "status", "ttft", "tps", "tokens", "cost", "details"] as const;
const SAFE_COLUMN_WIDTHS: RequestLogColumnWidths = {
  time: 136,
  app: 144,
  model: 232,
  effort: 112,
  transport: 112,
  status: 104,
  ttft: 80,
  tps: 80,
  tokens: 104,
  cost: 88,
  details: 192,
};

export function KeyDashboardPage() {
  const { t } = useTranslation();
  const requestGenerationRef = useRef(0);
  const inFlightRef = useRef(false);
  const [draftKey, setDraftKey] = useState("");
  const [initialRememberedKey, setInitialRememberedKey] = useState(getRememberedApiKey);
  const [rememberKey, setRememberKey] = useState(initialRememberedKey !== null);
  const [profile, setProfile] = useState<KeyDashboardProfile | null>(null);
  const [usage, setUsage] = useState<KeyUsage | null>(null);
  const [logs, setLogs] = useState<KeyDashboardRequestLogsResponse | null>(null);
  const [limit, setLimit] = useState(DEFAULT_LIMIT);
  const [offset, setOffset] = useState(0);
  // A translation key, so a visible error follows a language change.
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [connectedKey, setConnectedKey] = useState("");
  const [activeTab, setActiveTab] = useState("overview");
  const [groupRefreshVersion, setGroupRefreshVersion] = useState(0);
  const [groupReloadSignal, setGroupReloadSignal] = useState(0);

  const connected = profile !== null && usage !== null && logs !== null;
  const requests = useMemo(
    () => logs?.requests.map(toDashboardRequestLog) ?? [],
    [logs],
  );
  const stats = useMemo<DashboardStat[]>(
    () => usage ? [
      {
        label: t("keyDashboard.stats.requests"),
        value: formatCompactNumber(usage.request_count),
        icon: Activity,
        trend: [],
        trendColor: "#0ea5e9",
        accentClassName: "bg-sky-500/10 text-sky-700 dark:text-sky-400",
      },
      {
        label: t("keyDashboard.stats.totalTokens"),
        value: formatCompactNumber(usage.total_tokens),
        icon: Coins,
        trend: [],
        trendColor: "#8b5cf6",
        accentClassName: "bg-violet-500/10 text-violet-700 dark:text-violet-400",
      },
      {
        label: t("keyDashboard.stats.cachedTokens"),
        value: formatCompactNumber(usage.cached_input_tokens),
        icon: Database,
        trend: [],
        trendColor: "#10b981",
        accentClassName: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
      },
      {
        label: t("keyDashboard.stats.cost"),
        value: formatCurrency(usage.total_cost_usd),
        icon: DollarSign,
        trend: [],
        trendColor: "#f59e0b",
        accentClassName: "bg-amber-500/10 text-amber-700 dark:text-amber-400",
      },
    ] : [],
    [t, usage],
  );

  const clearConnection = useCallback(() => {
    requestGenerationRef.current += 1;
    inFlightRef.current = false;
    setError(null);
    setConnectedKey("");
    setActiveTab("overview");
    setInitialRememberedKey(null);
    forgetRememberedApiKey();
    setDraftKey("");
    setRememberKey(false);
    setProfile(null);
    setUsage(null);
    setLogs(null);
    setLimit(DEFAULT_LIMIT);
    setOffset(0);
    setIsLoading(false);
  }, []);

  const load = useCallback(async (
    apiKey: string,
    nextLimit: number,
    nextOffset: number,
    { remember = false, silent = false } = {},
  ) => {
    const generation = ++requestGenerationRef.current;
    inFlightRef.current = true;
    if (!silent) {
      setIsLoading(true);
      setError(null);
    }
    const disconnect = () => {
      if (generation !== requestGenerationRef.current) return;
      clearConnection();
      setError("keyDashboard.errors.invalidKey");
    };
    try {
      // Background refreshes leave a later log page alone so it does not shift under the reader.
      const data = await getKeyDashboardData(apiKey, nextLimit, nextOffset, !silent || nextOffset === 0, disconnect);
      if (generation !== requestGenerationRef.current) return;
      setError(null);
      setConnectedKey(apiKey);
      if (remember) rememberApiKey(apiKey);
      setProfile(data.profile);
      setUsage(data.usage);
      if (data.logs) setLogs(data.logs);
      setLimit(nextLimit);
      setOffset(nextOffset);
    } catch (caught) {
      if (generation !== requestGenerationRef.current) return;
      if (caught instanceof ApiError && caught.status === 401) {
        disconnect();
      } else {
        setError("keyDashboard.errors.loadFailed");
      }
    } finally {
      if (generation === requestGenerationRef.current) {
        inFlightRef.current = false;
        if (!silent) setIsLoading(false);
      }
    }
  }, [clearConnection]);

  useEffect(() => {
    if (!connectedKey || activeTab === "install") return;
    const refresh = () => {
      if (document.visibilityState !== "visible") return;
      if (activeTab === "group") setGroupReloadSignal((value) => value + 1);
      else if (!inFlightRef.current) void load(connectedKey, limit, offset, { silent: true });
    };
    const timer = window.setInterval(refresh, AUTO_REFRESH_MS);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [activeTab, connectedKey, limit, load, offset]);

  useEffect(() => {
    if (!initialRememberedKey) return;
    const restoreTimer = window.setTimeout(() => {
      setInitialRememberedKey(null);
      void load(initialRememberedKey, DEFAULT_LIMIT, 0);
    }, 0);
    return () => window.clearTimeout(restoreTimer);
  }, [initialRememberedKey, load]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const key = draftKey.trim();
    if (!key) {
      setError("keyDashboard.errors.keyRequired");
      return;
    }
    setDraftKey("");
    void load(key, DEFAULT_LIMIT, 0, { remember: rememberKey });
  };

  const handlePageChange = (nextLimit: number, nextOffset: number) => {
    if (!connectedKey) return;
    void load(connectedKey, nextLimit, nextOffset);
  };

  const handleInstallUnauthorized = useCallback(() => {
    clearConnection();
    setError("keyDashboard.errors.invalidKey");
  }, [clearConnection]);

  return (
    <div className="min-h-screen bg-background">
      <header className="border-b bg-card/80 backdrop-blur">
        <div className="mx-auto flex h-16 w-full max-w-[1500px] items-center justify-between px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <div className="hidden h-9 w-9 items-center justify-center rounded-lg bg-primary/10 text-primary sm:flex">
              <KeyRound className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="font-semibold">codex-lb</div>
              <div className="truncate text-xs text-muted-foreground">{t("keyDashboard.title")}</div>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1 sm:gap-2">
            <LanguageAndTheme />
            {connected ? (
              <>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={isLoading}
                  onClick={() => activeTab === "group"
                    ? setGroupRefreshVersion((value) => value + 1)
                    : handlePageChange(limit, offset)}
                >
                  {isLoading ? <Spinner size="sm" /> : <RefreshCw className="h-4 w-4" aria-hidden="true" />}
                  <span className="max-sm:sr-only">{t("keyDashboard.refresh")}</span>
                </Button>
                <Button type="button" variant="ghost" size="sm" onClick={clearConnection}>
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  <span className="max-sm:sr-only">{t("keyDashboard.disconnect")}</span>
                </Button>
              </>
            ) : null}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[1500px] px-4 py-8 sm:px-6">
        {!connected ? (
          <div className="mx-auto mt-[10vh] max-w-md rounded-xl border bg-card p-6 shadow-sm">
            <div className="mb-6 space-y-2 text-center">
              <h1 className="text-2xl font-semibold tracking-tight">{t("keyDashboard.welcomeTitle")}</h1>
              <p className="text-sm text-muted-foreground">{t("keyDashboard.welcomeDescription")}</p>
            </div>
            <form className="space-y-4" onSubmit={handleSubmit}>
              <div className="space-y-2">
                <Label htmlFor="key-dashboard-api-key">{t("keyDashboard.apiKeyLabel")}</Label>
                <Input
                  id="key-dashboard-api-key"
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  value={draftKey}
                  disabled={isLoading}
                  placeholder="sk-clb-…"
                  onChange={(event) => setDraftKey(event.target.value)}
                />
              </div>
              <div className="flex items-start gap-2">
                <Checkbox
                  id="key-dashboard-remember-key"
                  checked={rememberKey}
                  disabled={isLoading}
                  onCheckedChange={(checked) => setRememberKey(checked === true)}
                />
                <Label htmlFor="key-dashboard-remember-key" className="space-y-0.5 leading-tight">
                  <span className="block text-sm">{t("keyDashboard.rememberKey")}</span>
                  <span className="block text-xs font-normal text-muted-foreground">
                    {t("keyDashboard.rememberKeyDescription")}
                  </span>
                </Label>
              </div>
              {error ? <AlertMessage variant="error">{t(error)}</AlertMessage> : null}
              <Button className="w-full" type="submit" disabled={isLoading}>
                {isLoading ? <Spinner size="sm" /> : <KeyRound className="h-4 w-4" aria-hidden="true" />}
                {t("keyDashboard.connect")}
              </Button>
              <p className="text-center text-xs text-muted-foreground">{t("keyDashboard.securityNotice")}</p>
            </form>
          </div>
        ) : (
          <div className="space-y-8">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight">{t("keyDashboard.title")}</h1>
              <p className="mt-1 text-sm text-muted-foreground">{t("keyDashboard.description")}</p>
            </div>
            {error ? <AlertMessage variant="error">{t(error)}</AlertMessage> : null}
            <Tabs.Root value={activeTab} onValueChange={setActiveTab} className="space-y-6">
              <Tabs.List aria-label={t("keyDashboard.title")} className="flex gap-1 border-b">
                {(["overview", "group", "install"] as const).map((tab) => (
                  <Tabs.Trigger
                    key={tab}
                    value={tab}
                    className="border-b-2 border-transparent px-5 py-3 text-sm font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring data-[state=active]:border-primary data-[state=active]:text-foreground"
                  >
                    {t(`keyDashboard.tabs.${tab}`)}
                  </Tabs.Trigger>
                ))}
              </Tabs.List>
              <Tabs.Content value="overview" className="space-y-8 outline-none focus-visible:ring-2 focus-visible:ring-ring">
                <KeyProfileCard profile={profile} limits={usage.limits} />
                <StatsGrid stats={stats} />
                <section className="space-y-4" aria-labelledby="key-dashboard-recent-requests">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 id="key-dashboard-recent-requests" className="text-lg font-semibold">
                        {t("keyDashboard.recentRequests")}
                      </h2>
                      <p className="text-sm text-muted-foreground">{t("keyDashboard.recentRequestsDescription")}</p>
                    </div>
                  </div>
                  {isLoading && !logs ? <SpinnerBlock /> : (
                    <RecentRequestsTable
                      requests={requests}
                      accounts={[]}
                      total={logs.total}
                      limit={limit}
                      offset={offset}
                      hasMore={logs.hasMore}
                      visibleColumns={SAFE_COLUMNS}
                      columnWidths={SAFE_COLUMN_WIDTHS}
                      allowSensitiveDetails={false}
                      onLimitChange={(nextLimit) => handlePageChange(nextLimit, 0)}
                      onOffsetChange={(nextOffset) => handlePageChange(limit, nextOffset)}
                    />
                  )}
                </section>
              </Tabs.Content>
              <Tabs.Content value="group" className="min-w-0 outline-none focus-visible:ring-2 focus-visible:ring-ring">
                <KeyGroupPanel
                  key={groupRefreshVersion}
                  apiKey={connectedKey}
                  reloadSignal={groupReloadSignal}
                  onUnauthorized={handleInstallUnauthorized}
                />
              </Tabs.Content>
              <Tabs.Content value="install" className="outline-none focus-visible:ring-2 focus-visible:ring-ring">
                <KeyInstallPanel apiKey={connectedKey} onUnauthorized={handleInstallUnauthorized} />
              </Tabs.Content>
            </Tabs.Root>
          </div>
        )}
      </main>
    </div>
  );
}

function LanguageAndTheme() {
  const { t, i18n } = useTranslation();
  const isDark = useThemeStore((state) => state.theme === "dark");
  const setTheme = useThemeStore((state) => state.setTheme);
  const themeLabel = t(isDark ? "keyDashboard.themeToLight" : "keyDashboard.themeToDark");

  return (
    <>
      <div role="group" aria-label={t("keyDashboard.language")} className="flex h-8 rounded-md border bg-background p-0.5">
        {LANGUAGES.map((language) => (
          <button
            key={language.value}
            type="button"
            lang={language.value}
            aria-label={language.name}
            title={language.name}
            aria-pressed={i18n.resolvedLanguage === language.value}
            className="rounded-sm px-2 text-xs font-semibold text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring aria-pressed:bg-primary aria-pressed:text-primary-foreground"
            onClick={() => {
              // Toasts keep the text they were created with.
              toast.dismiss();
              void i18n.changeLanguage(language.value);
            }}
          >
            {language.short}
          </button>
        ))}
      </div>
      <Button type="button" variant="ghost" size="icon-sm" aria-label={themeLabel} title={themeLabel} onClick={() => setTheme(isDark ? "light" : "dark")}>
        {isDark ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
      </Button>
    </>
  );
}
