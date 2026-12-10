import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { usePagedRows } from "@/hooks/use-paged-rows";

const range = (length: number) => Array.from({ length }, (_, index) => index);

describe("usePagedRows", () => {
  it("shows 25 rows without controls and paginates the 26th", () => {
    const { result, rerender } = renderHook(({ count }) => usePagedRows(range(count)), {
      initialProps: { count: 25 },
    });
    expect(result.current.rows).toHaveLength(25);
    expect(result.current.pagination).toBeNull();

    rerender({ count: 26 });
    expect(result.current.rows).toHaveLength(25);
    expect(result.current.pagination).toMatchObject({ total: 26, offset: 0, hasMore: true });

    act(() => result.current.pagination?.onOffsetChange(25));
    expect(result.current.rows).toEqual([25]);
    expect(result.current.offset).toBe(25);
    expect(result.current.pagination?.hasMore).toBe(false);
  });

  it("falls back to the last page that still has rows", () => {
    const { result, rerender } = renderHook(({ count }) => usePagedRows(range(count)), {
      initialProps: { count: 26 },
    });
    act(() => result.current.pagination?.onOffsetChange(25));
    rerender({ count: 25 });
    expect(result.current.rows).toEqual(range(25));
    // Growing again must not jump back to the page that went away.
    rerender({ count: 26 });
    expect(result.current.rows).toEqual(range(25));
    rerender({ count: 0 });
    expect(result.current.rows).toEqual([]);
  });

  it("keeps every row reachable at a smaller page size", () => {
    const { result, rerender } = renderHook(({ count }) => usePagedRows(range(count)), {
      initialProps: { count: 26 },
    });
    act(() => result.current.pagination?.onOffsetChange(25));
    act(() => result.current.pagination?.onLimitChange(10));
    expect(result.current.rows).toEqual(range(10));
    rerender({ count: 25 });
    expect(result.current.pagination).toMatchObject({ total: 25, limit: 10, hasMore: true });
  });
});
