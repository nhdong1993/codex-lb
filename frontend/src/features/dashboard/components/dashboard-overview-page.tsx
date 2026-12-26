import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, KeyRound, RefreshCw, Users } from "lucide-react";
import { lazy, Suspense, useId, useState } from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";

import { AlertMessage } from "@/components/alert-message";
import { EmptyState } from "@/components/empty-state";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "@/components/lazy-recharts";
import type { SparklineChartProps } from "@/components/sparkline-chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { OVERVIEW_STATUS_ORDER, summarizeAccountsByPlan, type WindowOverview } from "@/features/accounts/overview";
import { getRequestLogs } from "@/features/dashboard/api";
import { DashboardViewTabs } from "@/features/dashboard/components/dashboard-view-tabs";
import { RecentRequestsTable } from "@/features/dashboard/components/recent-requests-table";
import { useDashboard } from "@/features/dashboard/hooks/use-dashboard";
import { useRequestLogTablePreferences } from "@/features/dashboard/hooks/use-request-log-table-preferences";
import {
  buildActivitySeries,
  buildQuotaColumns,
  REQUEST_STATUS_FILTERS,
  summarizeRequestLogs,
  type ActivityPoint,
  type RequestStatusFilter,
} from "@/features/dashboard/overview";
import { clientAppTag } from "@/features/dashboard/request-log-tags";
import {
  ApiKeyUsageWindowSchema,
  DEFAULT_API_KEY_USAGE_WINDOW,
  DEFAULT_OVERVIEW_TIMEFRAME,
  parseApiKeyUsageWindow,
  parseOverviewTimeframe,
  type AccountSummary,
  type ApiKeyUsageWindow,
  type DashboardApiKeyUsageRow,
  type DashboardApiKeyUsageSummary,
  type DashboardOverview,
  type OverviewTimeframe,
} from "@/features/dashboard/schemas";
import { buildDashboardView, formatCompactElapsed, type DashboardStat } from "@/features/dashboard/utils";
import { useDashboardPreferencesStore } from "@/hooks/use-dashboard-preferences";
import { useThemeStore } from "@/hooks/use-theme";
import { cn } from "@/lib/utils";
import { normalizeStatus, quotaBarColor, type DashboardAccountStatus } from "@/utils/account-status";
import { getErrorMessageOrNull } from "@/utils/errors";
import {
  formatChartDateTime,
  formatCompactNumber,
  formatPercentNullable,
  formatQuotaResetLabel,
  formatRate,
  formatSlug,
} from "@/utils/formatters";

const SparklineChart = lazy(() =>
  import("@/components/sparkline-chart").then((module) => ({
    default: (props: SparklineChartProps) => <module.SparklineChart {...props} />,
  })),
);

const TIMEFRAMES: { value: OverviewTimeframe; label: string }[] = [
  { value: "1d", label: "24h" },
  { value: "7d", label: "7d" },
  { value: "30d", label: "30d" },
];
const API_KEY_WINDOWS = ApiKeyUsageWindowSchema.options;
// Same first page as the Dashboard request log.
const REQUEST_PAGE_SIZE = 25;
const API_KEYS_COLLAPSED_LIMIT = 12;
const LARGE_GROUP_SIZE = 100;
const ALL_PLANS = "__all__";

// Same hues as StatusBadge, as solid fills.
const STATUS_FILL: Record<DashboardAccountStatus, string> = {
  active: "bg-emerald-500",
  paused: "bg-amber-500",
  limited: "bg-orange-500",
  exceeded: "bg-red-500",
  reauth: "bg-sky-500",
  deactivated: "bg-zinc-400",
};

type ChartMetric = "requests" | "tokens" | "errorRate";
const CHART_SERIES: Record<ChartMetric, { key: keyof ActivityPoint; color: string; labelKey: string }[]> = {
  requests: [
    { key: "requests", color: "#3b82f6", labelKey: "dashboard.overview.chart.requests" },
    { key: "errors", color: "#ef4444", labelKey: "dashboard.overview.chart.errors" },
  ],
  tokens: [{ key: "tokens", color: "#8b5cf6", labelKey: "dashboard.overview.chart.tokens" }],
  errorRate: [{ key: "errorRate", color: "#f59e0b", labelKey: "dashboard.overview.chart.errorRate" }],
};

export function DashboardOverviewPage() {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const timeframe = parseOverviewTimeframe(searchParams.get("overviewTimeframe"));
  const apiKeyWindow = parseApiKeyUsageWindow(searchParams.get("apiKeyWindow"));
  const dashboardQuery = useDashboard(timeframe, { weeklyPace: false, apiKeyWindow });
  const isDark = useThemeStore((state) => state.theme === "dark");
  const error = getErrorMessageOrNull(dashboardQuery.error);
  // A failed API key window switch keeps the last overview of the same timeframe, so the selector stays usable.
  const [lastLoadedOverview, setLastLoadedOverview] = useState<{ timeframe: OverviewTimeframe; data: DashboardOverview } | null>(
    null,
  );
  if (dashboardQuery.data && !dashboardQuery.isPlaceholderData) {
    if (lastLoadedOverview?.timeframe !== timeframe || lastLoadedOverview.data !== dashboardQuery.data) {
      setLastLoadedOverview({ timeframe, data: dashboardQuery.data });
    }
  } else if (lastLoadedOverview !== null && lastLoadedOverview.timeframe !== timeframe) {
    setLastLoadedOverview(null);
  }
  const retainedOverview =
    !dashboardQuery.data && error && lastLoadedOverview?.timeframe === timeframe ? lastLoadedOverview.data : null;
  const overview = dashboardQuery.data ?? retainedOverview;
  // The stat labels are translated inside the builder; the language is part of the input.
  void i18n.resolvedLanguage;
  const stats = overview ? buildDashboardView(overview, [], { isDark, showAccountBurnrate: false, weeklyPace: false }).stats : null;

  const handleTimeframeChange = (next: OverviewTimeframe) => {
    const params = new URLSearchParams(searchParams);
    if (next === DEFAULT_OVERVIEW_TIMEFRAME) {
      params.delete("overviewTimeframe");
    } else {
      params.set("overviewTimeframe", next);
    }
    setSearchParams(params);
  };

  const handleApiKeyWindowChange = (next: ApiKeyUsageWindow) => {
    const params = new URLSearchParams(searchParams);
    if (next === DEFAULT_API_KEY_USAGE_WINDOW) {
      params.delete("apiKeyWindow");
    } else {
      params.set("apiKeyWindow", next);
    }
    setSearchParams(params);
  };

  return (
    <div className="animate-fade-in-up space-y-5 sm:space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{t("dashboard.overview.title")}</h1>
          <p className="mt-1 hidden text-sm text-muted-foreground sm:block">{t("dashboard.overview.subtitle")}</p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          <DashboardViewTabs />
          <Segmented
            label={t("dashboard.overview.timeframe")}
            value={timeframe}
            options={TIMEFRAMES}
            onChange={handleTimeframeChange}
          />
          <button
            type="button"
            onClick={() => void queryClient.invalidateQueries({ queryKey: ["dashboard"] })}
            disabled={dashboardQuery.isFetching}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground disabled:pointer-events-none disabled:opacity-50"
            aria-label={t("dashboard.page.refresh")}
            title={t("dashboard.page.refresh")}
          >
            <RefreshCw className={cn("h-4 w-4", dashboardQuery.isFetching && "animate-spin")} aria-hidden="true" />
          </button>
        </div>
      </div>

      {error && !overview ? (
        <div className="space-y-3 rounded-xl border bg-card p-4">
          <div role="alert">
            <AlertMessage variant="error">{error}</AlertMessage>
          </div>
          <Button type="button" variant="outline" size="sm" onClick={() => void dashboardQuery.refetch()} disabled={dashboardQuery.isFetching}>
            {t("common.actions.retry")}
          </Button>
        </div>
      ) : !overview || !stats ? (
        <div data-testid="dashboard-overview-loading" className="space-y-3 sm:space-y-4">
          <div className="grid grid-cols-2 gap-2 sm:gap-3 xl:grid-cols-4">
            {[0, 1, 2, 3].map((index) => (
              <Skeleton key={index} className="h-28 rounded-2xl sm:h-40" />
            ))}
          </div>
          <Skeleton className="h-56 rounded-2xl sm:h-72" />
        </div>
      ) : (
        <>
          {error ? (
            // A failed poll keeps the last data on screen; say it is stale instead of passing it off as current.
            <div role="alert" className="flex flex-wrap items-center gap-3">
              <AlertMessage variant="error">{error}</AlertMessage>
              <Button type="button" variant="outline" size="sm" onClick={() => void dashboardQuery.refetch()} disabled={dashboardQuery.isFetching}>
                {t("common.actions.retry")}
              </Button>
            </div>
          ) : null}
          <section className="space-y-3 sm:space-y-4" aria-labelledby="overview-activity">
            <SectionTitle id="overview-activity">{t("dashboard.overview.activityTitle")}</SectionTitle>
            <div className={cn("grid grid-cols-2 gap-2 sm:gap-3", stats.length >= 5 ? "xl:grid-cols-5" : "xl:grid-cols-4")}>
              {stats.map((stat, index) => (
                <StatCard key={stat.label} stat={stat} index={index} />
              ))}
            </div>
            <ActivityChart
              points={buildActivitySeries(overview.trends)}
              bucketSeconds={overview.timeframe.bucketSeconds}
              windowMinutes={overview.timeframe.windowMinutes}
            />
          </section>

          <AccountsSection accounts={overview.accounts} />

          {overview.apiKeyUsage != null ? (
            <ApiKeysUsageSection
              summary={overview.apiKeyUsage}
              apiKeyWindow={apiKeyWindow}
              isUpdating={dashboardQuery.isPlaceholderData}
              isStaleError={retainedOverview !== null}
              onWindowChange={handleApiKeyWindowChange}
            />
          ) : null}
        </>
      )}

      <RequestsSection accounts={overview?.accounts ?? []} />
    </div>
  );
}

function SectionTitle({ id, children }: { id: string; children: React.ReactNode }) {
  return (
    <h2 id={id} className="text-[13px] font-medium uppercase tracking-wider text-muted-foreground">
      {children}
    </h2>
  );
}

function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex h-8 items-center rounded-md border bg-background p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className={cn(
            "inline-flex h-6 items-center rounded-[5px] px-2.5 text-xs font-medium text-muted-foreground transition-colors",
            option.value === value ? "bg-accent text-accent-foreground shadow-sm" : "hover:bg-accent/60 hover:text-accent-foreground",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

const COMPARISON_STYLES = {
  positive: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  negative: "bg-red-500/10 text-red-600 dark:text-red-400",
  neutral: "bg-muted text-muted-foreground",
} as const;

function StatCard({ stat, index }: { stat: DashboardStat; index: number }) {
  return (
    <div className="flex min-w-0 flex-col rounded-2xl border bg-card p-3 sm:p-4">
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium text-muted-foreground sm:text-sm">{stat.label}</span>
        {stat.comparison ? (
          <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold tabular-nums", COMPARISON_STYLES[stat.comparison.tone])}>
            {stat.comparison.text}
          </span>
        ) : null}
      </div>
      <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums wrap-anywhere sm:mt-2 sm:truncate sm:text-3xl" style={{ color: stat.trendColor }}>
        {stat.value}
      </p>
      {stat.meta ? <p className="mt-1 break-words text-xs text-muted-foreground sm:truncate">{stat.meta}</p> : null}
      {stat.trend.length > 0 ? (
        <div className="mt-auto pt-2">
          <Suspense fallback={<div style={{ height: 40 }} />}>
            <SparklineChart data={stat.trend} color={stat.trendColor} index={index} />
          </Suspense>
        </div>
      ) : null}
    </div>
  );
}

function ActivityChart({ points, bucketSeconds, windowMinutes }: { points: ActivityPoint[]; bucketSeconds: number; windowMinutes: number }) {
  const { t } = useTranslation();
  const [metric, setMetric] = useState<ChartMetric>("requests");
  const series = CHART_SERIES[metric];
  const formatValue = (value: number) => (metric === "errorRate" ? formatRate(value) : formatCompactNumber(value));
  const formatTick = (iso: string) => {
    const date = new Date(iso);
    if (windowMinutes <= 1_440) {
      return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    }
    return bucketSeconds < 86_400
      ? date.toLocaleString([], { month: "2-digit", day: "2-digit", hour: "2-digit" })
      : date.toLocaleDateString([], { month: "2-digit", day: "2-digit" });
  };

  return (
    <div className="rounded-2xl border bg-card p-3 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold">{t("dashboard.overview.chart.title")}</h3>
          <p className="text-xs text-muted-foreground">{t("dashboard.overview.chart.subtitle")}</p>
        </div>
        <Segmented
          label={t("dashboard.overview.chart.metric")}
          value={metric}
          options={[
            { value: "requests", label: t("dashboard.overview.chart.requests") },
            { value: "tokens", label: t("dashboard.overview.chart.tokens") },
            { value: "errorRate", label: t("dashboard.overview.chart.errorRate") },
          ]}
          onChange={setMetric}
        />
      </div>
      <ul className="mt-3 flex gap-4 text-xs">
        {series.map((item) => (
          <li key={item.key} className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ backgroundColor: item.color }} aria-hidden="true" />
            {t(item.labelKey)}
          </li>
        ))}
      </ul>
      <div className="mt-2 h-48 sm:h-64">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border)" />
            <XAxis dataKey="t" tickFormatter={formatTick} tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" minTickGap={32} />
            <YAxis tickFormatter={formatValue} tick={{ fontSize: 11 }} stroke="var(--muted-foreground)" width={48} />
            <Tooltip
              labelFormatter={(label: string) => formatChartDateTime(label)}
              formatter={(value: number, name: string) => [formatValue(value), t(series.find((item) => item.key === name)?.labelKey ?? name)]}
              contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12 }}
            />
            {series.map((item) => (
              <Area
                key={item.key}
                type="monotone"
                dataKey={item.key}
                stroke={item.color}
                strokeWidth={2}
                fill={item.color}
                fillOpacity={0.12}
                isAnimationActive={false}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function AccountsSection({ accounts }: { accounts: AccountSummary[] }) {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  // Not memoized: the next reset must move past resets that elapsed since the last poll.
  const groups = summarizeAccountsByPlan(accounts);
  const requestedPlan = searchParams.get("plan");
  // A plan that disappeared from the pool falls back to all plans.
  const group = groups.find((candidate) => candidate.plan === requestedPlan) ?? groups[0];
  const groupAccounts = group?.plan == null ? accounts : accounts.filter((account) => account.planType === group.plan);
  // Per-account marks stop being readable in large pools (thousands of free accounts); those show distributions.
  const distribution = (group?.total ?? 0) > LARGE_GROUP_SIZE;

  const handlePlanChange = (value: string) => {
    const params = new URLSearchParams(searchParams);
    if (value === ALL_PLANS) {
      params.delete("plan");
    } else {
      params.set("plan", value);
    }
    setSearchParams(params, { replace: true });
  };

  return (
    <section className="space-y-3 sm:space-y-4" aria-labelledby="overview-accounts">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle id="overview-accounts">{t("dashboard.overview.accounts.title")}</SectionTitle>
        <div className="h-px min-w-8 flex-1 bg-border" />
        {groups.length > 0 ? (
          <Select value={group?.plan ?? ALL_PLANS} onValueChange={handlePlanChange}>
            <SelectTrigger size="sm" className="w-48" aria-label={t("dashboard.overview.accounts.plan")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent align="end">
              {groups.map((candidate) => (
                <SelectItem key={candidate.plan ?? ALL_PLANS} value={candidate.plan ?? ALL_PLANS}>
                  {candidate.plan === null ? t("dashboard.overview.accounts.allPlans") : formatSlug(candidate.plan)} · {candidate.total}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}
      </div>
      {!group ? (
        <EmptyState icon={Users} title={t("accounts.list.emptyTitle")} description={t("accounts.list.emptyDescription")} />
      ) : (
        <div className={cn("grid gap-2 sm:gap-3", group.windows.length >= 3 ? "lg:grid-cols-2 xl:grid-cols-4" : "lg:grid-cols-3")}>
          <StatusTile accounts={groupAccounts} counts={group.statusCounts} total={group.total} distribution={distribution} />
          {group.windows.map((window) => (
            <QuotaTile key={window.key} window={window} accounts={groupAccounts} distribution={distribution} />
          ))}
        </div>
      )}
    </section>
  );
}

function StatusTile({
  accounts,
  counts,
  total,
  distribution,
}: {
  accounts: AccountSummary[];
  counts: Record<DashboardAccountStatus, number>;
  total: number;
  distribution: boolean;
}) {
  const { t } = useTranslation();
  const present = OVERVIEW_STATUS_ORDER.filter((status) => counts[status] > 0);
  // Grouped by status so each color reads as one block.
  const marks = distribution
    ? []
    : accounts
        .map((account) => ({ id: account.accountId, status: normalizeStatus(account.status) }))
        .sort((a, b) => OVERVIEW_STATUS_ORDER.indexOf(a.status) - OVERVIEW_STATUS_ORDER.indexOf(b.status));

  return (
    <div className="min-w-0 rounded-2xl border bg-card p-3 sm:p-5">
      <p className="text-sm font-medium text-muted-foreground">{t("dashboard.overview.accounts.status")}</p>
      <p className="mt-2 flex items-baseline gap-1.5">
        <span className="text-3xl font-semibold tabular-nums text-emerald-600 sm:text-4xl dark:text-emerald-400">{counts.active}</span>
        <span className="text-sm text-muted-foreground">{t("dashboard.overview.accounts.activeOf", { total })}</span>
      </p>
      {/* The legend carries the same counts as text. */}
      {distribution ? (
        <div data-testid="status-distribution" className="mt-3 flex h-3.5 overflow-hidden rounded-[3px] bg-muted sm:mt-4" aria-hidden="true">
          {present.map((status) => (
            <span key={status} className={STATUS_FILL[status]} style={{ width: `${(counts[status] / total) * 100}%` }} />
          ))}
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap gap-1 sm:mt-4" aria-hidden="true">
          {marks.map((mark) => (
            <span key={mark.id} title={t(`common.status.${mark.status}`)} className={cn("h-3.5 w-3.5 rounded-[3px]", STATUS_FILL[mark.status])} />
          ))}
        </div>
      )}
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs sm:mt-4">
        {present.map((status) => (
          <li key={status} className="flex items-center gap-1.5">
            <span className={cn("h-2 w-2 rounded-sm", STATUS_FILL[status])} aria-hidden="true" />
            <span className="text-muted-foreground">{t(`common.status.${status}`)}</span>
            <span className="font-semibold tabular-nums">{counts[status]}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function QuotaTile({
  window,
  accounts,
  distribution,
}: {
  window: WindowOverview;
  accounts: AccountSummary[];
  distribution: boolean;
}) {
  const { t } = useTranslation();
  const label = window.key === "primary" ? t("dashboard.overview.accounts.primary") : t(window.key === "secondary" ? "common.quota.weekly" : "common.quota.monthly");
  const avgUsed = window.avgRemaining === null ? null : 100 - window.avgRemaining;
  const average = formatPercentNullable(avgUsed);
  const summary =
    avgUsed === null
      ? t("dashboard.overview.accounts.columnsNoData", { window: label })
      : t("dashboard.overview.accounts.columnsSummary", { window: label, average, known: window.known });

  return (
    <div className="min-w-0 rounded-2xl border bg-card p-3 sm:p-5">
      <div className="flex items-baseline justify-between gap-2">
        <p className="text-sm font-medium text-muted-foreground">{label}</p>
        <p className="text-xs text-muted-foreground">
          {distribution ? t("dashboard.overview.accounts.byUsedPercent") : t("dashboard.overview.accounts.perAccount")}
        </p>
      </div>
      <p className="mt-2 flex items-baseline gap-1.5">
        <span
          className={cn(
            "text-3xl font-semibold tabular-nums sm:text-4xl",
            window.avgRemaining === null
              ? "text-muted-foreground"
              : window.avgRemaining >= 70
                ? "text-sky-500 dark:text-sky-400"
                : window.avgRemaining >= 30
                  ? "text-amber-600 dark:text-amber-400"
                  : "text-red-600 dark:text-red-400",
          )}
        >
          {avgUsed === null ? "–" : average}
        </span>
        <span className="text-sm text-muted-foreground">
          {avgUsed === null ? t("dashboard.overview.accounts.noData") : t("dashboard.overview.accounts.avgUsed")}
        </span>
      </p>
      {distribution ? <UsedHistogram window={window} summary={summary} /> : <AccountColumns accounts={accounts} window={window} summary={summary} />}
      <p className="mt-3 flex flex-wrap gap-x-2 text-xs text-muted-foreground">
        <span>
          {window.known === window.reporting
            ? t("dashboard.overview.accounts.allHaveData")
            : t("dashboard.overview.accounts.withData", { known: window.known, total: window.reporting })}
        </span>
        {distribution ? (
          <span className={cn(window.lowCount > 0 && "font-medium text-red-600 dark:text-red-400")}>
            · {t("dashboard.overview.accounts.lowCount", { count: window.lowCount })}
          </span>
        ) : null}
        {window.nextResetAt ? (
          <span>· {t("dashboard.overview.accounts.nextReset", { label: formatQuotaResetLabel(window.nextResetAt) })}</span>
        ) : null}
      </p>
    </div>
  );
}

function AccountColumns({ accounts, window, summary }: { accounts: AccountSummary[]; window: WindowOverview; summary: string }) {
  return (
    <div role="img" aria-label={summary} className="mt-3 flex h-16 items-end gap-px sm:mt-4 sm:h-24">
      {buildQuotaColumns(accounts, window.key).map((column) => (
        <div
          key={column.accountId}
          title={formatPercentNullable(column.usedPercent)}
          className="flex h-full min-w-[2px] flex-1 items-end rounded-[2px] bg-muted"
        >
          <div className={cn("w-full rounded-[2px]", quotaBarColor(column.remainingPercent))} style={{ height: `${column.filled * 10}%` }} />
        </div>
      ))}
    </div>
  );
}

/** Ten buckets of used percent (0–10 … 90–100), so the tile looks the same at 100 or 5,000 accounts. */
function UsedHistogram({ window, summary }: { window: WindowOverview; summary: string }) {
  const { t } = useTranslation();
  const bucketsId = useId();
  // `bins` counts remaining percent; reversed, bucket i holds roughly 10·i–10·(i+1) percent used.
  const buckets = [...window.bins].reverse().map((count, index) => ({
    from: index * 10,
    count,
    title: t("dashboard.overview.accounts.binTitle", { from: index * 10, to: index * 10 + 10, count }),
  }));
  const tallest = Math.max(1, ...window.bins);

  return (
    <>
      <div role="img" aria-label={summary} aria-describedby={bucketsId} className="mt-3 flex h-16 items-end gap-1 sm:mt-4 sm:h-24">
        {buckets.map((bucket) => (
          <div key={bucket.from} title={bucket.title} className="flex h-full flex-1 items-end rounded-[3px] bg-muted">
            <div
              className={cn("w-full rounded-[3px]", quotaBarColor(100 - bucket.from - 5))}
              style={{ height: `${(bucket.count / tallest) * 100}%` }}
            />
          </div>
        ))}
      </div>
      <p id={bucketsId} className="sr-only">
        {buckets.map((bucket) => bucket.title).join(", ")}
      </p>
      <div className="mt-1 flex justify-between text-[10px] tabular-nums text-muted-foreground">
        <span>0%</span>
        <span>100%</span>
      </div>
    </>
  );
}

function formatKeyErrorRate(errorCount: number, requestCount: number): string {
  if (errorCount <= 0 || requestCount <= 0) {
    return formatRate(0);
  }
  const rate = errorCount / requestCount;
  if (rate < 0.0005) {
    return "<0.1%";
  }
  return formatRate(rate);
}

function formatLastRequestAge(iso: string, t: (key: string, options?: Record<string, unknown>) => string): string {
  const elapsed = Date.now() - new Date(iso).getTime();
  // Clock skew can put a fresh timestamp slightly in the future.
  if (elapsed < 60_000) {
    return t("dashboard.overview.apiKeys.justNow");
  }
  const minutes = Math.floor(elapsed / 60_000);
  if (minutes < 60) {
    return t("dashboard.overview.apiKeys.agoMinutes", { count: minutes });
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    return t("dashboard.overview.apiKeys.agoHours", { count: hours });
  }
  return t("dashboard.overview.apiKeys.agoDays", { count: Math.floor(hours / 24) });
}

type ApiKeyStreamSlots = NonNullable<DashboardApiKeyUsageSummary["streamSlots"]>;

function formatHeldAge(iso: string, t: (key: string, options?: Record<string, unknown>) => string): string {
  const minutes = Math.floor(Math.max(0, Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return t("dashboard.overview.apiKeys.slots.ageUnderMinute");
  if (minutes < 60) return t("dashboard.overview.apiKeys.slots.ageMinutes", { count: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t("dashboard.overview.apiKeys.slots.ageHours", { count: hours });
  return t("dashboard.overview.apiKeys.slots.ageDays", { count: Math.floor(hours / 24) });
}

// Account stream slots held by a key: a resource count, not a "hung" verdict, so it carries no warning color.
function StreamSlotBadge({ count, oldestSlotAcquiredAt }: { count: number; oldestSlotAcquiredAt: string }) {
  const { t } = useTranslation();
  const age = formatHeldAge(oldestSlotAcquiredAt, t);
  return (
    <span
      role="img"
      aria-label={t("dashboard.overview.apiKeys.slots.badgeLabel", { count, age })}
      title={t("dashboard.overview.apiKeys.slots.tooltip")}
      className="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-primary/10 px-1.5 py-px font-mono text-[10px] tabular-nums text-primary"
    >
      <ArrowLeftRight className="h-2.5 w-2.5" aria-hidden="true" />
      {count} · {age}
    </span>
  );
}

function streamSlotSummaryText(
  slots: ApiKeyStreamSlots | undefined,
  t: (key: string, options?: Record<string, unknown>) => string,
): string {
  if (!slots || slots.status === "unavailable") return t("dashboard.overview.apiKeys.slots.unavailable");
  const total = t("dashboard.overview.apiKeys.slots.total", { count: slots.slotCount });
  return slots.status === "partial" ? t("dashboard.overview.apiKeys.slots.partial", { total }) : total;
}

// Fleet-wide slot total and sample state; shown beside the key count, including while a window change is pending.
function StreamSlotSummary({ slots }: { slots: ApiKeyStreamSlots | undefined }) {
  const { t } = useTranslation();
  const partial = slots?.status === "partial";
  return (
    <span
      title={t(partial ? "dashboard.overview.apiKeys.slots.partialHint" : "dashboard.overview.apiKeys.slots.totalTooltip")}
      className={cn("text-xs tabular-nums text-muted-foreground", partial && "text-amber-600 dark:text-amber-400")}
    >
      {streamSlotSummaryText(slots, t)}
    </span>
  );
}

function ApiKeysUsageSection({
  summary,
  apiKeyWindow,
  isUpdating,
  isStaleError,
  onWindowChange,
}: {
  summary: DashboardApiKeyUsageSummary;
  apiKeyWindow: ApiKeyUsageWindow;
  isUpdating: boolean;
  isStaleError: boolean;
  onWindowChange: (next: ApiKeyUsageWindow) => void;
}) {
  const { t } = useTranslation();
  const rows = summary.rows;
  const windowOptions = API_KEY_WINDOWS.map((value) => ({ value, label: apiKeyWindowLabel(t, value) }));
  // Never infer a missing summary.window from the newly selected apiKeyWindow during pending/stale transitions.
  const knownDisplayedWindow = summary.window ?? null;
  const isTransitionOrStale =
    isUpdating || isStaleError || (knownDisplayedWindow !== null && knownDisplayedWindow !== apiKeyWindow);

  const countLabel =
    summary.usedKeyCount > rows.length
      ? t("dashboard.overview.apiKeys.showingTop", { shown: rows.length, total: summary.usedKeyCount })
      : t("dashboard.overview.apiKeys.keyCount", { count: summary.usedKeyCount });

  return (
    <section className="space-y-3" aria-labelledby="overview-api-keys">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle id="overview-api-keys">{t("dashboard.overview.apiKeys.title")}</SectionTitle>
        {!isTransitionOrStale ? (
          <>
            <span className="text-xs font-medium tabular-nums text-muted-foreground">{countLabel}</span>
            <StreamSlotSummary slots={summary.streamSlots} />
          </>
        ) : null}
        <div className="h-px min-w-8 flex-1 bg-border" />
        <Segmented
          label={t("dashboard.overview.apiKeys.window")}
          value={apiKeyWindow}
          options={windowOptions}
          onChange={onWindowChange}
        />
      </div>

      {/* Key only the chip body so expansion resets on every window change (clicks and browser Back/Forward) while keeping Segmented focus intact. */}
      <ApiKeysChipCard
        key={apiKeyWindow}
        summary={summary}
        apiKeyWindow={apiKeyWindow}
        knownDisplayedWindow={knownDisplayedWindow}
        countLabel={countLabel}
        isUpdating={isUpdating}
        isStaleError={isStaleError}
        isTransitionOrStale={isTransitionOrStale}
      />
    </section>
  );
}

// Phones: name and age on the first line, metric columns below; from sm every cell joins one row grid.
// App tags take a last full-width line and get their own column only from lg, where they fit unclipped.
const API_KEY_ROW_GRID =
  "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-2 gap-y-1 sm:grid-cols-[minmax(0,1fr)_4rem_4.5rem_4.5rem_3.25rem_minmax(7rem,9rem)] sm:gap-x-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_4rem_4.5rem_4.5rem_3.25rem_minmax(7rem,9rem)]";
const API_KEY_METRIC_GRID =
  "col-span-2 grid grid-cols-[3.5rem_4rem_2.75rem_minmax(0,1fr)] items-center gap-x-2 sm:contents";

type ApiKeyLimitRule = NonNullable<DashboardApiKeyUsageRow["limits"]>[number];

function limitPercent(rule: ApiKeyLimitRule): number {
  // Scale before dividing so whole percentages (58/100) stay exact under Math.floor.
  return rule.maxValue > 0 ? (rule.currentValue * 100) / rule.maxValue : 0;
}

// Costs are stored in microdollars; keep sub-cent precision so a positive amount never reads $0.00.
function formatUsdMicros(micros: number): string {
  const dollars = micros / 1_000_000;
  if (micros === 0 || dollars >= 0.01) return `$${dollars.toFixed(2)}`;
  return `$${dollars.toFixed(6).replace(/0+$/, "")}`;
}

function formatLimitValue(rule: ApiKeyLimitRule, value: number): string {
  return rule.limitType === "cost_usd" ? formatUsdMicros(value) : formatCompactNumber(value);
}

function limitBarColor(percent: number): string {
  return percent >= 90 ? "bg-red-500" : percent >= 70 ? "bg-orange-500" : "bg-primary";
}

function ApiKeyUsageRowItem({ row, showSlots }: { row: DashboardApiKeyUsageRow; showSlots: boolean }) {
  const { t } = useTranslation();
  const [showLimits, setShowLimits] = useState(false);
  const detailsId = useId();
  const limits = row.limits ?? [];
  const appTags = (row.clientApps ?? []).map((code) => ({ code, ...clientAppTag(code) }));
  const worst = limits.reduce<ApiKeyLimitRule | null>(
    (top, rule) => (top === null || limitPercent(rule) > limitPercent(top) ? rule : top),
    null,
  );
  // Thresholds and bar width use the raw ratio; the label rounds down so it never overstates usage.
  const worstRaw = worst ? limitPercent(worst) : 0;
  const worstPercent = Math.floor(worstRaw);
  const windowLabel = (rule: ApiKeyLimitRule) =>
    t(`apiKeys.limitWindows.${rule.limitWindow}`, { defaultValue: rule.limitWindow });
  const reqText = t("dashboard.overview.apiKeys.reqShort", { count: formatCompactNumber(row.requestCount) });
  const tokText = t("dashboard.overview.apiKeys.tokShort", { count: formatCompactNumber(row.totalTokens) });
  const cachedText = t("common.units.cachedShort", { count: formatCompactNumber(row.cachedInputTokens) });
  const errText = t("dashboard.overview.apiKeys.errShort", { count: formatCompactNumber(row.errorCount) });
  const errorRateText = formatKeyErrorRate(row.errorCount, row.requestCount);
  const tooltip = `${row.name} — ${[reqText, tokText, cachedText, `${errText} (${errorRateText})`].join(" · ")}`;
  const srLabel = (key: string) => <span className="sr-only">{t(`dashboard.overview.apiKeys.columns.${key}`)}: </span>;

  return (
    <div role="listitem" title={tooltip} className="px-1 py-1.5 text-xs">
      <div className={API_KEY_ROW_GRID}>
        <span className="flex min-w-0 items-center gap-2">
          <span
            className={cn("h-1.5 w-1.5 shrink-0 rounded-full", row.errorCount > 0 ? "bg-red-500" : "bg-emerald-500")}
            aria-hidden="true"
          />
          {/* Lines break before items shrink, so the badge drops under a long name instead of squeezing it to nothing. */}
          <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="min-w-0 max-w-full truncate font-medium text-foreground">{row.name}</span>
            {showSlots && row.streamSlots && row.oldestSlotAcquiredAt ? (
              <StreamSlotBadge count={row.streamSlots} oldestSlotAcquiredAt={row.oldestSlotAcquiredAt} />
            ) : null}
          </span>
        </span>
        <span
          data-testid="api-key-apps"
          className={cn(
            "order-last col-span-full min-w-0 flex-wrap gap-1 pl-3.5 text-[11px] text-muted-foreground lg:order-none lg:col-span-1 lg:flex lg:pl-0",
            appTags.length > 0 ? "flex" : "hidden",
          )}
        >
          {srLabel("apps")}
          {appTags.length > 0
            ? appTags.map((tag) => (
                <Badge
                  key={tag.code}
                  variant="outline"
                  title={tag.labelKey ? undefined : tag.label}
                  className={cn("max-w-full border-transparent px-1.5 py-0 text-[10px]", tag.className)}
                >
                  <span className="truncate">{tag.labelKey ? t(tag.labelKey) : tag.label}</span>
                </Badge>
              ))
            : "—"}
        </span>
        <span className="text-right text-[11px] tabular-nums text-muted-foreground">
          {row.lastRequestAt ? (
            <time dateTime={row.lastRequestAt}>{formatLastRequestAge(row.lastRequestAt, t)}</time>
          ) : null}
        </span>
        <div className={cn(API_KEY_METRIC_GRID, "font-mono text-[11px] tabular-nums text-muted-foreground")}>
          <span className="text-right">
            {srLabel("requests")}
            <span>{formatCompactNumber(row.requestCount)}</span>
          </span>
          <span className="text-right">
            {srLabel("tokens")}
            <span>{formatCompactNumber(row.totalTokens)}</span>
          </span>
          <span className={cn("text-right", row.errorCount > 0 && "font-medium text-red-600 dark:text-red-400")}>
            {srLabel("errors")}
            <span>{formatCompactNumber(row.errorCount)}</span>
          </span>
          {worst ? (
            <button
              type="button"
              aria-expanded={showLimits}
              aria-controls={detailsId}
              onClick={() => setShowLimits((open) => !open)}
              className="grid min-w-0 grid-cols-[minmax(1.5rem,1fr)_auto] items-center gap-x-1.5 rounded-sm text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 min-[380px]:flex"
            >
              <span className="sr-only">{t("dashboard.overview.apiKeys.columns.limit")}: </span>
              <span
                role="progressbar"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.min(100, worstPercent)}
                aria-label={t("dashboard.overview.apiKeys.limitBarLabel", { name: row.name, window: windowLabel(worst) })}
                className="h-1.5 min-w-6 flex-1 overflow-hidden rounded-full bg-muted"
              >
                <span
                  className={cn("block h-full rounded-full", limitBarColor(worstRaw))}
                  style={{ width: `${Math.min(100, worstRaw)}%` }}
                />
              </span>
              <span className="shrink-0 text-foreground">{worstPercent}%</span>
              <span className="col-span-2 min-w-0 truncate font-sans">
                {/* The cell is narrow: lifetime gets a short label, the details keep "(no reset)". */}
                {worst.limitWindow === "lifetime"
                  ? t("dashboard.overview.apiKeys.lifetimeShort")
                  : windowLabel(worst)}
              </span>
            </button>
          ) : (
            <span>{srLabel("limit")}—</span>
          )}
        </div>
      </div>
      {worst && showLimits ? (
        <ul
          id={detailsId}
          aria-label={t("dashboard.overview.apiKeys.limitDetails", { name: row.name })}
          className="mt-1 space-y-0.5 pl-3.5 font-mono text-[11px] text-muted-foreground"
        >
          {limits.map((rule) => (
            <li key={rule.id} className="break-words">
              {t(`apiKeys.limitTypes.${rule.limitType}`, { defaultValue: rule.limitType })} {windowLabel(rule)}
              {rule.modelFilter ? ` · ${rule.modelFilter}` : ""}: {formatLimitValue(rule, rule.currentValue)} /{" "}
              {formatLimitValue(rule, rule.maxValue)} ({Math.floor(limitPercent(rule))}%)
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function apiKeyWindowLabel(t: TFunction, window: ApiKeyUsageWindow): string {
  return window === "today" ? t("dashboard.overview.apiKeys.windowToday") : window;
}

function apiKeyEmptyText(t: TFunction, window: ApiKeyUsageWindow): string {
  return window === "today"
    ? t("dashboard.overview.apiKeys.emptyToday")
    : t("dashboard.overview.apiKeys.emptyWindow", { window });
}

function ApiKeysChipCard({
  summary,
  apiKeyWindow,
  knownDisplayedWindow,
  countLabel,
  isUpdating,
  isStaleError,
  isTransitionOrStale,
}: {
  summary: DashboardApiKeyUsageSummary;
  apiKeyWindow: ApiKeyUsageWindow;
  knownDisplayedWindow: ApiKeyUsageWindow | null;
  countLabel: string;
  isUpdating: boolean;
  isStaleError: boolean;
  isTransitionOrStale: boolean;
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(false);
  const rows = summary.rows;
  const showSlots = summary.streamSlots !== undefined && summary.streamSlots.status !== "unavailable";
  const unlistedKeys = showSlots ? (summary.streamSlots?.unlistedKeys ?? []) : [];
  const canExpand = rows.length > API_KEYS_COLLAPSED_LIMIT;
  const visibleRows = canExpand && !expanded ? rows.slice(0, API_KEYS_COLLAPSED_LIMIT) : rows;
  const hiddenCount = rows.length - visibleRows.length;

  // Same label on both sides (Today in another timezone) reads as previous data, not "Today data · loading Today".
  const shownWindow = knownDisplayedWindow !== apiKeyWindow ? knownDisplayedWindow : null;
  const requested = apiKeyWindowLabel(t, apiKeyWindow);
  const transitionStatusText = isStaleError
    ? shownWindow
      ? t("dashboard.overview.apiKeys.staleWindowError", { shown: apiKeyWindowLabel(t, shownWindow), requested })
      : t("dashboard.overview.apiKeys.stalePreviousWindowError", { requested })
    : shownWindow
      ? t("dashboard.overview.apiKeys.loadingWindow", { shown: apiKeyWindowLabel(t, shownWindow), requested })
      : t("dashboard.overview.apiKeys.loadingPreviousWindow", { requested });

  const emptyText = knownDisplayedWindow
    ? apiKeyEmptyText(t, knownDisplayedWindow)
    : isTransitionOrStale
      ? t("dashboard.overview.apiKeys.emptyPreviousWindow")
      : apiKeyEmptyText(t, apiKeyWindow);

  return (
    <div
      aria-busy={isUpdating || undefined}
      className={cn(
        "rounded-2xl border bg-card p-3 transition-opacity",
        (isUpdating || isStaleError) && "opacity-60",
      )}
    >
      {isTransitionOrStale ? (
        <div
          role="status"
          className={cn(
            "mb-2 flex flex-wrap items-center justify-between gap-2 border-b pb-2 text-xs",
            isStaleError ? "text-amber-600 dark:text-amber-400" : "text-muted-foreground",
          )}
        >
          <span>{transitionStatusText}</span>
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-medium tabular-nums">{countLabel}</span>
            <StreamSlotSummary slots={summary.streamSlots} />
          </span>
        </div>
      ) : null}
      {rows.length === 0 ? (
        <div className="flex items-center justify-center gap-2 py-2 text-xs text-muted-foreground">
          <KeyRound className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{emptyText}</span>
        </div>
      ) : (
        <>
          {/* Focusable so keyboard users can scroll it in browsers that do not focus scroll regions (WebKit). */}
          <div
            tabIndex={0}
            data-testid="api-keys-scroll"
            aria-label={t("dashboard.overview.apiKeys.title")}
            className="max-h-[min(50dvh,24rem)] overflow-y-auto rounded-md pr-0.5 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            <div
              data-testid="api-keys-columns"
              aria-hidden="true"
              className={cn(
                API_KEY_ROW_GRID,
                "sticky top-0 z-10 border-b bg-card px-1 pt-0.5 pb-1 text-[10px] font-medium text-muted-foreground",
              )}
            >
              <span className="hidden pl-3.5 sm:block">{t("dashboard.overview.apiKeys.columns.key")}</span>
              <span className="hidden lg:block">{t("dashboard.overview.apiKeys.columns.apps")}</span>
              <span className="hidden text-right sm:block">{t("dashboard.overview.apiKeys.columns.lastUsed")}</span>
              <div className={API_KEY_METRIC_GRID}>
                <span className="text-right">{t("dashboard.overview.apiKeys.columns.requests")}</span>
                <span className="text-right">{t("dashboard.overview.apiKeys.columns.tokens")}</span>
                <span className="text-right">{t("dashboard.overview.apiKeys.columns.errors")}</span>
                <span>{t("dashboard.overview.apiKeys.columns.limit")}</span>
              </div>
            </div>
            <div role="list" aria-label={t("dashboard.overview.apiKeys.title")} className="divide-y">
              {visibleRows.map((row) => (
                <ApiKeyUsageRowItem key={row.apiKeyId} row={row} showSlots={showSlots} />
              ))}
            </div>
          </div>

          {canExpand ? (
            <div className="mt-2.5 flex items-center justify-between gap-2 border-t pt-2 text-xs text-muted-foreground">
              <span className="tabular-nums">
                {t("dashboard.overview.apiKeys.visibleRange", {
                  shown: visibleRows.length,
                  total: rows.length,
                })}
              </span>
              <button
                type="button"
                aria-expanded={expanded}
                onClick={() => setExpanded((prev) => !prev)}
                className="font-medium text-primary hover:underline"
              >
                {expanded
                  ? t("dashboard.overview.apiKeys.showLess")
                  : t("dashboard.overview.apiKeys.showMore", { count: hiddenCount })}
              </button>
            </div>
          ) : null}
        </>
      )}
      {unlistedKeys.length > 0 ? (
        <div className="mt-2.5 border-t pt-2">
          <p className="mb-1 text-[11px] font-medium text-muted-foreground">
            {t("dashboard.overview.apiKeys.slots.unlisted")}
          </p>
          {/* Every live key is listed (no cap); a bounded scroll keeps a long list inside the card. */}
          <ul
            aria-label={t("dashboard.overview.apiKeys.slots.unlisted")}
            className="max-h-[min(30dvh,12rem)] divide-y overflow-y-auto pr-0.5"
          >
            {unlistedKeys.map((entry) => (
              <li key={entry.apiKeyId} className="flex min-w-0 items-center gap-2 px-1 py-1 text-xs">
                <span className="min-w-0 truncate font-medium text-foreground">{entry.name}</span>
                <StreamSlotBadge count={entry.streamSlots} oldestSlotAcquiredAt={entry.oldestSlotAcquiredAt} />
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function RequestsSection({ accounts }: { accounts: AccountSummary[] }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const switchId = useId();
  const refreshSeconds = useDashboardPreferencesStore((state) => state.refreshSeconds);
  const { visibleColumns, columnWidths, setColumnWidth } = useRequestLogTablePreferences();
  const [statusFilter, setStatusFilter] = useState<RequestStatusFilter>("all");
  const [limit, setLimit] = useState(REQUEST_PAGE_SIZE);
  const [offset, setOffset] = useState(0);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const logsQuery = useQuery({
    queryKey: ["dashboard", "overview-requests", statusFilter, limit, offset],
    queryFn: () => getRequestLogs({ limit, offset, statuses: [...REQUEST_STATUS_FILTERS[statusFilter]] }),
    refetchInterval: autoRefresh ? refreshSeconds * 1_000 : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: autoRefresh,
    placeholderData: keepPreviousData,
  });
  const page = logsQuery.data;
  const summary = summarizeRequestLogs(page?.requests ?? []);

  const handleFilterChange = (next: RequestStatusFilter) => {
    setStatusFilter(next);
    setOffset(0);
  };

  return (
    <section className="space-y-3 sm:space-y-4" aria-labelledby="overview-requests">
      <div className="flex flex-wrap items-center gap-3">
        <SectionTitle id="overview-requests">{t("dashboard.overview.requests.title")}</SectionTitle>
        <div className="h-px min-w-8 flex-1 bg-border" />
        <Segmented
          label={t("dashboard.overview.requests.filter")}
          value={statusFilter}
          options={[
            { value: "all", label: t("dashboard.overview.requests.all") },
            { value: "success", label: t("dashboard.overview.requests.success") },
            { value: "errors", label: t("dashboard.overview.requests.errors") },
          ]}
          onChange={handleFilterChange}
        />
        <div className="flex items-center gap-2">
          <Switch id={switchId} checked={autoRefresh} onCheckedChange={setAutoRefresh} />
          <Label htmlFor={switchId} className="text-xs font-medium">
            {t("dashboard.overview.requests.autoRefresh")}
          </Label>
        </div>
      </div>

      {logsQuery.error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <AlertMessage variant="error">{logsQuery.error.message}</AlertMessage>
          <Button type="button" variant="outline" size="sm" onClick={() => void logsQuery.refetch()} disabled={logsQuery.isFetching}>
            {t("common.actions.retry")}
          </Button>
        </div>
      ) : null}

      {page ? (
        <>
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 sm:gap-3 xl:grid-cols-6">
            <SummaryItem label={t("dashboard.overview.requests.rows")} value={String(summary.count)} />
            <SummaryItem
              label={t("dashboard.overview.requests.errorRows")}
              value={summary.errorShare === null ? "–" : `${summary.errorCount} (${formatRate(summary.errorShare)})`}
              tone={summary.errorCount > 0 ? "text-red-600 dark:text-red-400" : undefined}
            />
            <SummaryItem label={t("dashboard.overview.requests.avgLatency")} value={formatCompactElapsed(roundOrNull(summary.avgLatencyMs)) ?? "–"} />
            <SummaryItem label={t("dashboard.overview.requests.p95Latency")} value={formatCompactElapsed(summary.p95LatencyMs) ?? "–"} />
            <SummaryItem
              label={t("dashboard.overview.requests.tokens")}
              value={`${summary.inputTokens === null ? "–" : formatCompactNumber(summary.inputTokens)} → ${summary.outputTokens === null ? "–" : formatCompactNumber(summary.outputTokens)}`}
            />
            <SummaryItem label={t("dashboard.overview.requests.cache")} value={summary.cacheShare === null ? "–" : formatRate(summary.cacheShare)} />
          </dl>
          <RecentRequestsTable
            requests={page.requests}
            accounts={accounts}
            total={page.total}
            limit={limit}
            offset={offset}
            hasMore={page.hasMore}
            filtersApplied={statusFilter !== "all"}
            visibleColumns={visibleColumns}
            columnWidths={columnWidths}
            onColumnWidthChange={setColumnWidth}
            onLimitChange={(next) => {
              setLimit(next);
              setOffset(0);
            }}
            onOffsetChange={setOffset}
            onConversationClick={(conversationId) => navigate(`/dashboard?${new URLSearchParams({ conversationId })}`)}
          />
        </>
      ) : logsQuery.isPending ? (
        <Skeleton className="h-64 rounded-2xl" />
      ) : null}
    </section>
  );
}

function roundOrNull(value: number | null): number | null {
  return value === null ? null : Math.round(value);
}

function SummaryItem({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="min-w-0 rounded-xl border bg-card px-3 py-2 sm:px-4 sm:py-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={cn("mt-1 text-base wrap-anywhere sm:truncate sm:text-lg font-semibold tabular-nums", tone)}>{value}</dd>
    </div>
  );
}
