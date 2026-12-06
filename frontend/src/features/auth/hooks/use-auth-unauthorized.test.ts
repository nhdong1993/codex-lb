import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { ApiError } from "@/lib/api-client";

let registeredUnauthorizedHandler: (() => void) | null = null;
const getAuthSession = vi.fn();

vi.mock("@/features/auth/api", () => ({
  acceptInvite: vi.fn(),
  getAuthSession,
  loginGuest: vi.fn(),
  loginPassword: vi.fn(),
  logout: vi.fn(),
  logoutAll: vi.fn(),
  verifyTotp: vi.fn(),
}));

vi.mock("@/lib/api-client", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    code: string;

    constructor({ message, status, code }: { message: string; status: number; code: string }) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.code = code;
    }
  },
  setUnauthorizedHandler: (handler: (() => void) | null) => {
    registeredUnauthorizedHandler = handler;
  },
}));

describe("useAuthStore unauthorized handler", () => {
  beforeEach(() => {
    getAuthSession.mockReset();
    vi.clearAllMocks();
  });

  it("refreshes server auth state on 401 handling", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");
    getAuthSession.mockResolvedValue({
      passwordRequired: false,
      authenticated: false,
      totpRequiredOnLogin: false,
      totpConfigured: false,
      bootstrapRequired: true,
      bootstrapTokenConfigured: true,
      authMode: "standard",
      passwordManagementEnabled: true,
      passwordSessionActive: false,
      role: "guest",
      permissions: ["read"],
      guestAccessEnabled: true,
      guestPasswordRequired: true,
    });

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      bootstrapRequired: false,
      bootstrapTokenConfigured: false,
      guestAccessEnabled: true,
      guestPasswordRequired: false,
      error: "boom",
    });

    expect(registeredUnauthorizedHandler).not.toBeNull();
    registeredUnauthorizedHandler?.();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(getAuthSession).toHaveBeenCalledTimes(1);

    const next = useAuthStore.getState();
    expect(next.authenticated).toBe(false);
    expect(next.initialized).toBe(true);
    expect(next.error).toBeNull();
    expect(next.bootstrapRequired).toBe(true);
    expect(next.bootstrapTokenConfigured).toBe(true);
    expect(next.guestPasswordRequired).toBe(true);
  });

  it("clears write permissions for guest deployments on 401 handling", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ["read", "write"],
      canWrite: true,
      guestAccessEnabled: true,
      guestPasswordRequired: true,
    });

    expect(registeredUnauthorizedHandler).not.toBeNull();
    registeredUnauthorizedHandler?.();

    const next = useAuthStore.getState();
    expect(next.authenticated).toBe(false);
    expect(next.role).toBe("guest");
    expect(next.permissions).toEqual([]);
    expect(next.canWrite).toBe(false);
    expect(next.user).toBeNull();
    // The gate stays on its spinner until the follow-up refresh settles.
    expect(next.initialized).toBe(false);
  });

  it("keeps admin upgrade login visible after a failed password attempt", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "guest",
      permissions: ["read"],
      canWrite: false,
      guestAccessEnabled: true,
      guestPasswordRequired: false,
      adminLoginRequested: true,
      error: "Invalid password",
    });

    expect(registeredUnauthorizedHandler).not.toBeNull();
    registeredUnauthorizedHandler?.();

    expect(getAuthSession).not.toHaveBeenCalled();
    const next = useAuthStore.getState();
    expect(next.authenticated).toBe(true);
    expect(next.role).toBe("guest");
    expect(next.adminLoginRequested).toBe(true);
    expect(next.error).toBe("Invalid password");
  });

  it("skips session refresh while admin login request is in progress", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");
    const { loginPassword } = await import("@/features/auth/api");

    let rejectLogin: ((error: Error) => void) | null = null;
    (loginPassword as Mock).mockImplementation(
      () =>
        new Promise((_, reject) => {
          rejectLogin = reject;
        }),
    );

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "guest",
      permissions: ["read"],
      canWrite: false,
      guestAccessEnabled: true,
      guestPasswordRequired: false,
      adminLoginRequested: false,
      error: null,
    });

    const loginPromise = useAuthStore.getState().login("wrong-pass");

    expect(registeredUnauthorizedHandler).not.toBeNull();
    registeredUnauthorizedHandler?.();

    expect(getAuthSession).toHaveBeenCalledTimes(0);
    expect(rejectLogin).not.toBeNull();
    const failLogin = rejectLogin as unknown as (error: Error) => void;

    failLogin(
      new ApiError({
        message: "Invalid credentials",
        status: 401,
        code: "invalid_credentials",
      }),
    );
    await expect(loginPromise).rejects.toBeInstanceOf(ApiError);

    const next = useAuthStore.getState();
    expect(next.adminLoginRequested).toBe(true);
    expect(next.initialized).toBe(true);
    expect(next.loading).toBe(false);
  });

  it("gives logout precedence over a passive refreshSession started while logout is in flight", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");
    const { logout } = await import("@/features/auth/api");

    let resolveLogout: (() => void) | null = null;
    (logout as Mock).mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          resolveLogout = resolve;
        }),
    );

    const adminSession = {
      passwordRequired: true,
      localPasswordConfigured: true,
      authenticated: true,
      totpRequiredOnLogin: false,
      totpConfigured: false,
      bootstrapRequired: false,
      bootstrapTokenConfigured: false,
      authMode: "standard",
      passwordManagementEnabled: true,
      passwordSessionActive: true,
      role: "admin",
      permissions: ["read", "write", "accounts:read:all", "api_keys:read:all"],
      guestAccessEnabled: true,
      guestPasswordRequired: false,
    };
    const guestSession = {
      ...adminSession,
      authenticated: false,
      passwordSessionActive: false,
      role: "guest",
      permissions: [],
    };
    getAuthSession.mockResolvedValueOnce(adminSession).mockResolvedValueOnce(guestSession);

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ["read", "write", "accounts:read:all", "api_keys:read:all"],
      canWrite: true,
      guestAccessEnabled: true,
      adminLoginRequested: false,
      loading: false,
      error: null,
    });

    // 1. Start logout (held open before POST /logout resolves)
    const logoutPromise = useAuthStore.getState().logout();
    expect(resolveLogout).not.toBeNull();

    // 2. Passive refreshSession starts DURING logout and resolves FIRST with the still-current admin session
    const midLogoutRead = await useAuthStore.getState().refreshSession();
    expect(midLogoutRead.role).toBe("admin");

    // 3. Complete POST /logout; logout MUST still clear privileges and apply the post-logout guest session
    (resolveLogout as unknown as () => void)();
    await logoutPromise;

    const finalState = useAuthStore.getState();
    expect(finalState.authenticated).toBe(false);
    expect(finalState.role).toBe("guest");
    expect(finalState.permissions).toEqual([]);
    expect(finalState.canWrite).toBe(false);
    expect(finalState.loading).toBe(false);
  });

  it("releases password-login 401 suppression when a login is superseded, without clearing a newer login", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");
    const { loginPassword, logout } = await import("@/features/auth/api");

    const loginResolvers: Array<(value: unknown) => void> = [];
    (loginPassword as Mock).mockImplementation(
      () =>
        new Promise((resolve) => {
          loginResolvers.push(resolve);
        }),
    );
    (logout as Mock).mockResolvedValue(undefined);

    const adminSession = {
      passwordRequired: true,
      localPasswordConfigured: true,
      authenticated: true,
      totpRequiredOnLogin: false,
      totpConfigured: false,
      bootstrapRequired: false,
      bootstrapTokenConfigured: false,
      authMode: "standard",
      passwordManagementEnabled: true,
      passwordSessionActive: true,
      role: "admin",
      permissions: ["read", "write"],
      guestAccessEnabled: true,
      guestPasswordRequired: false,
    };
    const guestSession = {
      ...adminSession,
      authenticated: false,
      passwordSessionActive: false,
      role: "guest",
      permissions: ["read"],
    };
    getAuthSession.mockResolvedValue(guestSession);

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ["read", "write"],
      canWrite: true,
      guestAccessEnabled: true,
      adminLoginRequested: false,
      error: null,
    });

    // Overlap login #1 and login #2: finishing login #1 must NOT clear login #2's 401 guard
    const login1 = useAuthStore.getState().login("pass-1");
    const login2 = useAuthStore.getState().login("pass-2");
    expect(loginResolvers).toHaveLength(2);

    loginResolvers[0]?.(adminSession);
    await login1;

    // Login #2 is still in flight -> 401 handler stays suppressed
    getAuthSession.mockClear();
    registeredUnauthorizedHandler?.();
    expect(getAuthSession).not.toHaveBeenCalled();

    // Supersede login #2 with logout, then finish login #2 -> guard count reaches 0
    await useAuthStore.getState().logout();
    loginResolvers[1]?.(adminSession);
    await login2;

    // Now simulate an authenticated state and trigger an ordinary 401 -> normal recovery MUST run
    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ["read", "write"],
      canWrite: true,
      adminLoginRequested: false,
    });
    getAuthSession.mockClear();
    registeredUnauthorizedHandler?.();
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(getAuthSession).toHaveBeenCalledTimes(1);
    expect(useAuthStore.getState().role).toBe("guest");
    expect(useAuthStore.getState().authenticated).toBe(false);
  });

  it("applies logout's authoritative post-logout session even while an older superseded login is still pending", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");
    const { loginPassword, logout } = await import("@/features/auth/api");

    let resolveOlderLogin: ((value: unknown) => void) | null = null;
    (loginPassword as Mock).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveOlderLogin = resolve;
        }),
    );
    (logout as Mock).mockResolvedValue(undefined);

    const adminSession = {
      passwordRequired: true,
      localPasswordConfigured: true,
      authenticated: true,
      totpRequiredOnLogin: false,
      totpConfigured: false,
      bootstrapRequired: false,
      bootstrapTokenConfigured: false,
      authMode: "standard",
      passwordManagementEnabled: true,
      passwordSessionActive: true,
      role: "admin",
      permissions: ["read", "write"],
      guestAccessEnabled: true,
      guestPasswordRequired: false,
    };
    const authoritativeGuestSession = {
      ...adminSession,
      authenticated: true,
      passwordSessionActive: false,
      role: "guest",
      permissions: ["read"],
      guestPasswordRequired: true,
    };
    getAuthSession.mockResolvedValueOnce(authoritativeGuestSession);

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ["read", "write"],
      canWrite: true,
      guestAccessEnabled: true,
      guestPasswordRequired: false,
      adminLoginRequested: false,
    });

    // Older login starts and stays pending while logout runs and completes
    const olderLogin = useAuthStore.getState().login("pass-old");
    await useAuthStore.getState().logout();

    // Logout MUST apply the authoritative post-logout session (not stay stuck on []/false)
    expect(useAuthStore.getState().role).toBe("guest");
    expect(useAuthStore.getState().permissions).toEqual(["read"]);
    expect(useAuthStore.getState().guestPasswordRequired).toBe(true);
    expect(useAuthStore.getState().loading).toBe(false);

    // Older superseded login settling late MUST NOT overwrite the guest session
    (resolveOlderLogin as unknown as (value: unknown) => void)(adminSession);
    await olderLogin;
    expect(useAuthStore.getState().role).toBe("guest");
    expect(useAuthStore.getState().permissions).toEqual(["read"]);
    expect(useAuthStore.getState().guestPasswordRequired).toBe(true);
  });

  it("clears local privileges and resyncs session when logoutEverywhere returns 401 while keeping the failure visible", async () => {
    const { useAuthStore } = await import("@/features/auth/hooks/use-auth");
    const { logoutAll } = await import("@/features/auth/api");

    const expiredError = new ApiError({
      message: "Session expired",
      status: 401,
      code: "unauthorized",
    });
    (logoutAll as Mock).mockImplementation(async () => {
      // Simulate api-client invoking the registered unauthorized handler on 401 before throwing
      registeredUnauthorizedHandler?.();
      throw expiredError;
    });
    getAuthSession.mockResolvedValueOnce({
      passwordRequired: true,
      localPasswordConfigured: true,
      authenticated: false,
      totpRequiredOnLogin: false,
      totpConfigured: false,
      bootstrapRequired: false,
      bootstrapTokenConfigured: false,
      authMode: "standard",
      passwordManagementEnabled: true,
      passwordSessionActive: false,
      role: "guest",
      permissions: [],
      guestAccessEnabled: false,
      guestPasswordRequired: false,
    });

    useAuthStore.setState({
      authenticated: true,
      initialized: true,
      role: "admin",
      permissions: ["read", "write"],
      canWrite: true,
      adminLoginRequested: false,
      loading: false,
      error: null,
    });

    await expect(useAuthStore.getState().logoutEverywhere()).rejects.toBe(expiredError);

    expect(getAuthSession).toHaveBeenCalledTimes(1);
    const next = useAuthStore.getState();
    expect(next.authenticated).toBe(false);
    expect(next.role).toBe("guest");
    expect(next.permissions).toEqual([]);
    expect(next.canWrite).toBe(false);
    expect(next.loading).toBe(false);
  });
});
