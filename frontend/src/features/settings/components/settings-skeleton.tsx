import { Skeleton } from "@/components/ui/skeleton";

const CARD_ROWS = [6, 1, 3];

/** Mirrors the loaded page: section navigation next to the General cards. */
export function SettingsSkeleton() {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[11rem_minmax(0,1fr)] lg:gap-6">
      <Skeleton className="h-11 rounded-xl lg:h-96" />
      <div className="space-y-4">
        {CARD_ROWS.map((rows) => (
          <div key={rows} className="space-y-3 rounded-xl border bg-card p-5">
            <div className="flex items-center gap-2.5">
              <Skeleton className="h-8 w-8 rounded-lg" />
              <div className="space-y-1">
                <Skeleton className="h-4 w-24" />
                <Skeleton className="h-3 w-48" />
              </div>
            </div>
            {Array.from({ length: rows }, (_, index) => (
              <Skeleton key={index} className="h-12 w-full rounded-lg" />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
