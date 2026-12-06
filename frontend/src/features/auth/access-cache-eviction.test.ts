import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { installAccessCacheEviction } from "@/features/auth/access-cache-eviction";
import { useAuthStore } from "@/features/auth/hooks/use-auth";

function seed(client: QueryClient) {
  client.setQueryData(["settings", "upstream-proxy"], { endpoints: [] });
  client.setQueryData(["api-keys", "list"], [{ id: "key_1" }]);
  client.setQueryData(["api-keys", "trends", "key_1"], { points: [] });
  client.setQueryData(["sticky-sessions", { limit: 50 }], { entries: [] });
  client.setQueryData(["accounts"], [{ accountId: "acc_primary" }]);
}

describe("installAccessCacheEviction", () => {
  beforeEach(() => {
    // The store boots least-privilege; start each case from a write-capable
    // session so the true -> false transition under test actually happens.
    useAuthStore.setState({ role: "admin", permissions: ["read", "write"], canWrite: true });
  });

  afterEach(() => {
    useAuthStore.setState({ role: "admin", permissions: ["read", "write"], canWrite: true });
  });

  it("removes write-only query data when write access is lost and leaves the rest", () => {
    const client = new QueryClient();
    seed(client);
    const unsubscribe = installAccessCacheEviction(client);

    useAuthStore.setState({ canWrite: false });

    expect(client.getQueryData(["settings", "upstream-proxy"])).toBeUndefined();
    expect(client.getQueryData(["api-keys", "list"])).toBeUndefined();
    expect(client.getQueryData(["api-keys", "trends", "key_1"])).toBeUndefined();
    expect(client.getQueryData(["sticky-sessions", { limit: 50 }])).toBeUndefined();
    expect(client.getQueryData(["accounts"])).toEqual([{ accountId: "acc_primary" }]);
    unsubscribe();
  });

  it("does not evict when write access is gained or unchanged", () => {
    const client = new QueryClient();
    useAuthStore.setState({ canWrite: false });
    const unsubscribe = installAccessCacheEviction(client);
    seed(client);

    useAuthStore.setState({ canWrite: true });
    useAuthStore.setState({ role: "admin" });

    expect(client.getQueryData(["settings", "upstream-proxy"])).toEqual({ endpoints: [] });
    expect(client.getQueryData(["api-keys", "list"])).toEqual([{ id: "key_1" }]);
    expect(client.getQueryData(["sticky-sessions", { limit: 50 }])).toEqual({ entries: [] });
    unsubscribe();
  });

  it("removes the people and roles lists when users:manage is lost or another account signs in", () => {
    const client = new QueryClient();
    useAuthStore.setState({ permissions: ["read", "write", "users:manage:all"], user: { id: "u1", username: "admin", displayName: null, role: { id: "r1", slug: "admin", name: "Admin", kind: "preset" } } });
    const unsubscribe = installAccessCacheEviction(client);
    const seedPeople = () => {
      client.setQueryData(["dashboard-users", "list"], [{ id: "u1" }]);
      client.setQueryData(["dashboard-roles", "list"], [{ id: "r1" }]);
    };

    seedPeople();
    useAuthStore.setState({ permissions: ["read", "write"] });
    expect(client.getQueryData(["dashboard-users", "list"])).toBeUndefined();
    expect(client.getQueryData(["dashboard-roles", "list"])).toBeUndefined();

    useAuthStore.setState({ permissions: ["read", "write", "users:manage:all"] });
    seedPeople();
    useAuthStore.setState({ user: { id: "u2", username: "ops", displayName: null, role: { id: "r2", slug: "operator", name: "Operator", kind: "preset" } } });
    expect(client.getQueryData(["dashboard-users", "list"])).toBeUndefined();

    seedPeople();
    useAuthStore.setState({ role: "admin" });
    expect(client.getQueryData(["dashboard-users", "list"])).toEqual([{ id: "u1" }]);
    unsubscribe();
    useAuthStore.setState({ user: null, permissions: ["read", "write"] });
  });

  it("stops watching after unsubscribe", () => {
    const client = new QueryClient();
    seed(client);
    installAccessCacheEviction(client)();

    useAuthStore.setState({ canWrite: false });

    expect(client.getQueryData(["settings", "upstream-proxy"])).toEqual({ endpoints: [] });
  });

  it("cancels and removes dashboard queries when api_keys:read:all is lost, account changes, or role changes", async () => {
    const client = new QueryClient();
    const cancelSpy = vi.spyOn(client, "cancelQueries");
    const removeSpy = vi.spyOn(client, "removeQueries");
    useAuthStore.setState({
      role: "admin",
      permissions: ["read", "write", "accounts:read:all", "api_keys:read:all"],
      canWrite: true,
      user: {
        id: "u-admin-1",
        username: "admin1",
        displayName: null,
        role: { id: "r1", slug: "admin", name: "Admin", kind: "preset" },
      },
    });
    const unsubscribe = installAccessCacheEviction(client);

    // 1. In-flight abort + cache eviction when downgraded from :all to :own
    let capturedSignal: AbortSignal | undefined;
    const inflight = client
      .fetchQuery({
        queryKey: ["dashboard", "overview", "7d", "without-weekly-pace", "u-admin-1:admin:all"],
        queryFn: ({ signal }) =>
          new Promise((resolve) => {
            capturedSignal = signal;
            signal.addEventListener("abort", () => resolve("aborted"));
          }),
      })
      .catch(() => undefined);
    await Promise.resolve();
    client.setQueryData(["dashboard", "projections", "u-admin-1:admin:all"], { weeklyCreditPace: { topApiKeys: [{ name: "k1" }] } });

    useAuthStore.setState({
      permissions: ["read", "accounts:read:all", "api_keys:read:own"],
      canWrite: false,
    });
    await inflight;

    expect(capturedSignal?.aborted).toBe(true);
    expect(cancelSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(removeSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(client.getQueryData(["dashboard", "projections", "u-admin-1:admin:all"])).toBeUndefined();

    // 2. Account switch all(A) -> all(B) also cancels and removes dashboard cache
    useAuthStore.setState({
      permissions: ["read", "write", "accounts:read:all", "api_keys:read:all"],
      canWrite: true,
    });
    client.setQueryData(["dashboard", "overview", "7d", "u-admin-1:admin:all"], { apiKeyUsage: { usedKeyCount: 1, rows: [] } });
    cancelSpy.mockClear();
    removeSpy.mockClear();

    useAuthStore.setState({
      user: {
        id: "u-admin-2",
        username: "admin2",
        displayName: null,
        role: { id: "r1", slug: "admin", name: "Admin", kind: "preset" },
      },
    });
    expect(cancelSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(removeSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(client.getQueryData(["dashboard", "overview", "7d", "u-admin-1:admin:all"])).toBeUndefined();

    // 3. Single-password admin (user: null) -> guest role downgrade evicts dashboard cache
    useAuthStore.setState({
      user: null,
      role: "admin",
      permissions: ["read", "write", "accounts:read:all", "api_keys:read:all"],
      canWrite: true,
    });
    client.setQueryData(["dashboard", "overview", "7d", "anon:admin:all"], { apiKeyUsage: { usedKeyCount: 1, rows: [] } });
    cancelSpy.mockClear();
    removeSpy.mockClear();

    useAuthStore.setState({
      role: "guest",
      permissions: ["read", "accounts:read:all"],
      canWrite: false,
    });
    expect(cancelSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(removeSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(client.getQueryData(["dashboard", "overview", "7d", "anon:admin:all"])).toBeUndefined();

    // 4. Same-user assigned-role change dropping accounts:write:all while keeping coarse role="admin" and api_keys:read:all
    useAuthStore.setState({
      authenticated: true,
      role: "admin",
      permissions: ["read", "write", "accounts:read:all", "accounts:write:all", "api_keys:read:all"],
      canWrite: true,
      user: {
        id: "u-same",
        username: "operator",
        displayName: null,
        role: { id: "r-admin", slug: "admin", name: "Admin", kind: "preset" },
      },
    });
    let roleChangeSignal: AbortSignal | undefined;
    const inflightRoleChange = client
      .fetchQuery({
        queryKey: ["dashboard", "overview", "7d", "without-weekly-pace", "role-before"],
        queryFn: ({ signal }) =>
          new Promise((resolve) => {
            roleChangeSignal = signal;
            signal.addEventListener("abort", () => resolve("aborted"));
          }),
      })
      .catch(() => undefined);
    await Promise.resolve();
    client.setQueryData(["dashboard", "overview", "7d", "role-before"], {
      accounts: [{ email: "private-owner@example.com" }],
    });
    cancelSpy.mockClear();
    removeSpy.mockClear();

    useAuthStore.setState({
      role: "admin",
      permissions: ["read", "accounts:read:all", "api_keys:read:all"],
      canWrite: false,
      user: {
        id: "u-same",
        username: "operator",
        displayName: null,
        role: { id: "r-auditor", slug: "auditor", name: "Auditor", kind: "custom" },
      },
    });
    await inflightRoleChange;

    expect(roleChangeSignal?.aborted).toBe(true);
    expect(cancelSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(removeSpy).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
    expect(client.getQueryData(["dashboard", "overview", "7d", "role-before"])).toBeUndefined();

    // 5. Unchanged access fingerprint does NOT evict dashboard queries
    client.setQueryData(["dashboard", "overview", "7d", "role-after"], { ok: true });
    cancelSpy.mockClear();
    removeSpy.mockClear();
    useAuthStore.setState({ loading: true });
    expect(cancelSpy).not.toHaveBeenCalled();
    expect(removeSpy).not.toHaveBeenCalled();
    expect(client.getQueryData(["dashboard", "overview", "7d", "role-after"])).toEqual({ ok: true });

    unsubscribe();
    useAuthStore.setState({
      authenticated: true,
      loading: false,
      user: null,
      role: "admin",
      permissions: ["read", "write"],
      canWrite: true,
    });
  });
});
