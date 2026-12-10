import { useIsFetching, useQueryClient, type Query, type QueryClient, type QueryKey } from "@tanstack/react-query";
import { useCallback, useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, type Location } from "react-router-dom";

const EMPTY_QUERY_KEYS: readonly QueryKey[] = [];
const READER_INPUT_EVENTS = ["wheel", "touchmove", "pointerdown", "keydown"] as const;

// Where the reader left each history entry, by location key, per running app. On
// Back the browser would jump to the element named by the hash instead.
const entryPositions = new WeakMap<QueryClient, Map<string, number>>();

function positionsOf(queryClient: QueryClient): Map<string, number> {
  const positions = entryPositions.get(queryClient) ?? new Map<string, number>();
  entryPositions.set(queryClient, positions);
  return positions;
}

/**
 * Scrolls to `targetId` once per history entry, after the target has mounted and
 * the queries that change the layout above it have settled; returning to that
 * entry holds the position where the reader left it. Input from the reader ends
 * either. Pass `undefined` while the current URL does
 * not point at the target.
 */
export function useScrollToAnchor(
  targetId: string | undefined,
  waitForQueryKeys: readonly QueryKey[] = EMPTY_QUERY_KEYS,
): void {
  const queryClient = useQueryClient();
  const location = useLocation();
  const settledLocation = useRef<Location | null>(null);
  const isLayoutQuery = useCallback(
    (query: Query) =>
      waitForQueryKeys.some((prefix) =>
        prefix.every((value, index) => Object.is(query.queryKey[index], value)),
      ),
    [waitForQueryKeys],
  );
  const fetchingQueries = useIsFetching({ predicate: isLayoutQuery });

  // A layout effect, so it stops before the next page or section scrolls to its top.
  useLayoutEffect(() => {
    if (!targetId) {
      return;
    }
    const remember = () => {
      if (settledLocation.current === location) {
        positionsOf(queryClient).set(location.key, window.scrollY);
      }
    };
    window.addEventListener("scroll", remember, { passive: true });
    return () => window.removeEventListener("scroll", remember);
  }, [location, queryClient, targetId]);

  useEffect(() => {
    if (!targetId || settledLocation.current === location) {
      return;
    }
    const positions = positionsOf(queryClient);
    const saved = positions.get(location.key);
    let frame = 0;
    const stop = () => {
      observer.disconnect();
      window.cancelAnimationFrame(frame);
      READER_INPUT_EVENTS.forEach((type) => window.removeEventListener(type, settle, true));
    };
    const settle = () => {
      stop();
      settledLocation.current = location;
    };
    const attempt = () => {
      // Held through every late load, wherever it is, until the reader takes over.
      if (saved !== undefined) {
        window.scrollTo({ top: saved, behavior: "instant" });
        return;
      }
      // The rendered count and the live one: a result counts once it is on the page.
      const layoutReady = fetchingQueries === 0 && queryClient.isFetching({ predicate: isLayoutQuery }) === 0;
      const target = document.getElementById(targetId);
      if (target && layoutReady) {
        target.scrollIntoView({ block: "start" });
        positions.set(location.key, window.scrollY);
        settle();
      }
    };
    const schedule = () => {
      window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(attempt);
    };
    // Cards and their rows mount later: the target may be missing, the page too short.
    const observer = new MutationObserver(schedule);
    observer.observe(document.body, { childList: true, subtree: true });
    READER_INPUT_EVENTS.forEach((type) => window.addEventListener(type, settle, { capture: true, passive: true }));
    schedule();
    return stop;
  }, [fetchingQueries, isLayoutQuery, location, queryClient, targetId]);
}
