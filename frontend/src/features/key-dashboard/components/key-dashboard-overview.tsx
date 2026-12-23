import { Activity, Coins, Database, DollarSign } from "lucide-react";
import { type ReactNode, useMemo } from "react";
import { useTranslation } from "react-i18next";

import { RecentRequestsTable } from "@/features/dashboard/components/recent-requests-table";
import { StatsGrid } from "@/features/dashboard/components/stats-grid";
import type { RequestLogColumnWidths } from "@/features/dashboard/request-log-columns";
import type { DashboardStat } from "@/features/dashboard/utils";
import { KeyProfileCard } from "@/features/key-dashboard/components/key-profile-card";
import {
  toDashboardRequestLog,
  type KeyDashboardProfile,
  type KeyDashboardRequestLogsResponse,
  type KeyUsage,
} from "@/features/key-dashboard/schemas";
import { formatCompactNumber, formatCurrency } from "@/utils/formatters";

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

type KeyDashboardOverviewProps = {
  profile: KeyDashboardProfile;
  usage: KeyUsage;
  usageTrend: ReactNode;
  logs: KeyDashboardRequestLogsResponse;
  limit: number;
  offset: number;
  onPageChange: (limit: number, offset: number) => void;
};

export function KeyDashboardOverview({ profile, usage, usageTrend, logs, limit, offset, onPageChange }: KeyDashboardOverviewProps) {
  const { t } = useTranslation();
  const requests = useMemo(
    () => logs.requests.map(toDashboardRequestLog),
    [logs],
  );
  const stats = useMemo<DashboardStat[]>(
    () => [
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
    ],
    [t, usage],
  );

  return (
    <>
      <KeyProfileCard profile={profile} limits={usage.limits} usageTrend={usageTrend} />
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
          onLimitChange={(nextLimit) => onPageChange(nextLimit, 0)}
          onOffsetChange={(nextOffset) => onPageChange(limit, nextOffset)}
        />
      </section>
    </>
  );
}
