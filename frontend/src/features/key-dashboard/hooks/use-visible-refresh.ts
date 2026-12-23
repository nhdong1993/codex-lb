import { useEffect } from "react";

const AUTO_REFRESH_MS = 30_000;

/** Calls `refresh` every `intervalMs` (30 seconds by default) while the document is visible, and once when it becomes visible again. */
export function useVisibleRefresh(refresh: () => void, enabled: boolean, intervalMs = AUTO_REFRESH_MS): void {
  useEffect(() => {
    if (!enabled) return;
    const refreshIfVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    const timer = window.setInterval(refreshIfVisible, intervalMs);
    document.addEventListener("visibilitychange", refreshIfVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refreshIfVisible);
    };
  }, [enabled, intervalMs, refresh]);
}
