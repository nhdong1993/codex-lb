import { format } from "date-fns";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useVisibleRefresh } from "@/features/key-dashboard/hooks/use-visible-refresh";
import type { KeyDashboardUsageTrend } from "@/features/key-dashboard/schemas";
import { ApiError } from "@/lib/api-client";
import { formatCompactNumber, formatCurrency } from "@/utils/formatters";

const METRICS = {
  requests: { field: "requestCount", format: formatCompactNumber },
  tokens: { field: "totalTokens", format: formatCompactNumber },
  cost: { field: "totalCostUsd", format: formatCurrency },
} as const;
const RANGES = { "24h": 24, "7d": 168 } as const;
// Hourly data moves slowly, so it is read far less often than the rest of Overview.
const REFRESH_MS = 5 * 60_000;

type Props = {
  /** Must keep its identity between renders: a new function reloads the panel. */
  loadTrend: (signal: AbortSignal) => Promise<KeyDashboardUsageTrend>;
  refreshSignal: number;
  onUnauthorized?: () => void;
};

/** Loads on its own, so a slow or failed trend never holds back the rest of Overview. */
export function KeyUsageTrend({ loadTrend, refreshSignal, onUnauthorized }: Props) {
  const { t } = useTranslation();
  const [trend, setTrend] = useState<KeyDashboardUsageTrend | null>(null);
  const [failed, setFailed] = useState(false);
  const [reloads, setReloads] = useState(0);
  const [metric, setMetric] = useState<keyof typeof METRICS>("requests");
  const [range, setRange] = useState<keyof typeof RANGES>("24h");
  const [hovered, setHovered] = useState<number | null>(null);

  // An automatic reload waits for the pending request; a manual one replaces it.
  const pendingRef = useRef(false);
  const autoReload = useCallback(() => {
    if (!pendingRef.current) setReloads((value) => value + 1);
  }, []);
  useVisibleRefresh(autoReload, true, REFRESH_MS);
  useEffect(() => {
    const controller = new AbortController();
    pendingRef.current = true;
    loadTrend(controller.signal).then((next) => {
      if (controller.signal.aborted) return;
      setTrend(next);
      setFailed(false);
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) onUnauthorized?.();
      else setFailed(true);
    }).finally(() => {
      if (!controller.signal.aborted) pendingRef.current = false;
    });
    return () => controller.abort();
  }, [loadTrend, onUnauthorized, refreshSignal, reloads]);

  const { field, format: formatValue } = METRICS[metric];
  const hours = trend?.hours.slice(-RANGES[range]) ?? [];
  const values = hours.map((hour) => hour[field]);
  const peak = Math.max(0, ...values);
  const points = values.map((value, index) => `${index},${peak > 0 ? 38 - (value / peak) * 36 : 38}`).join(" ");
  const summary = t("keyDashboard.trend.summary", {
    total: formatValue(values.reduce((sum, value) => sum + value, 0)),
    peak: formatValue(peak),
  });
  const hoveredHour = hovered === null ? undefined : hours[hovered];

  return (
    <section className="rounded-lg border p-3" aria-label={t("keyDashboard.trend.title")}>
      <div className="flex flex-wrap justify-between gap-2">
        <Choice legend={t("keyDashboard.group.daily.metric")} name="key-trend-metric" value={metric} onChange={setMetric}
          options={{ requests: t("keyDashboard.group.requests"), tokens: t("keyDashboard.group.daily.tokens"), cost: t("keyDashboard.group.cost") }} />
        <Choice legend={t("keyDashboard.trend.window")} name="key-trend-window" value={range} onChange={setRange}
          options={{ "24h": "24h", "7d": "7D" }} />
      </div>
      <svg role="img" aria-label={summary} aria-hidden={trend === null} viewBox={`0 0 ${Math.max(1, hours.length - 1)} 40`} preserveAspectRatio="none"
        className="mt-1.5 block h-7 w-full" onPointerLeave={() => setHovered(null)}
        onPointerMove={(event) => {
          const { left, width } = event.currentTarget.getBoundingClientRect();
          const index = Math.floor(((event.clientX - left) / width) * hours.length);
          setHovered(Math.min(Math.max(index, 0), hours.length - 1));
        }}>
        <polyline points={points} fill="none" className="stroke-sky-500" strokeWidth={1.5} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        {hoveredHour ? (
          <line x1={hovered ?? 0} x2={hovered ?? 0} y1={0} y2={40} stroke="var(--muted-foreground)" vectorEffect="non-scaling-stroke" />
        ) : null}
      </svg>
      <p className="mt-1.5 flex min-h-4 flex-wrap justify-between gap-x-2 text-xs tabular-nums text-muted-foreground">
        <span>{trend ? summary : null}</span>
        {failed ? <span role="alert">{t("keyDashboard.trend.failed")}</span> : null}
        {hoveredHour ? (
          <span className="font-medium text-foreground">
            {format(new Date(hoveredHour.start), "HH:mm dd/MM")} · {formatValue(hoveredHour[field])}
          </span>
        ) : null}
      </p>
    </section>
  );
}

function Choice<T extends string>({ legend, name, value, options, onChange }: {
  legend: string;
  name: string;
  value: T;
  options: Record<T, string>;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="flex gap-0.5 rounded-md bg-muted/60 p-0.5">
      <legend className="sr-only">{legend}</legend>
      {(Object.keys(options) as T[]).map((option) => (
        <label key={option} className="cursor-pointer">
          <input type="radio" name={name} checked={value === option} onChange={() => onChange(option)} className="peer sr-only" />
          <span className="block rounded px-2 py-0.5 text-xs text-muted-foreground peer-checked:bg-background peer-checked:text-foreground peer-checked:shadow-xs peer-focus-visible:ring-2 peer-focus-visible:ring-ring">
            {options[option]}
          </span>
        </label>
      ))}
    </fieldset>
  );
}
