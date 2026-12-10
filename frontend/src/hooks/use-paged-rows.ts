import { useState } from "react";

const DEFAULT_PAGE_SIZE = 25;

/**
 * Client-side paging for a list the API returns in full. `pagination` holds the
 * `PaginationControls` props, or null while every row fits on one default page.
 */
export function usePagedRows<T>(allRows: readonly T[]) {
  const [limit, setLimit] = useState(DEFAULT_PAGE_SIZE);
  const [requestedOffset, setOffset] = useState(0);
  const total = allRows.length;
  // Removing rows can empty the current page; move to the last one that has any.
  const offset = Math.min(requestedOffset, Math.max(0, Math.ceil(total / limit) - 1) * limit);
  if (offset !== requestedOffset) {
    setOffset(offset);
  }

  return {
    rows: allRows.slice(offset, offset + limit),
    offset,
    pagination:
      total > Math.min(limit, DEFAULT_PAGE_SIZE)
        ? {
            total,
            limit,
            offset,
            hasMore: offset + limit < total,
            onLimitChange: (next: number) => {
              setLimit(next);
              setOffset(0);
            },
            onOffsetChange: setOffset,
          }
        : null,
  };
}
