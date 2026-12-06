import { ApiError, setUnauthorizedHandler } from "@/lib/api-client";
import { create } from "zustand";

import {
  acceptInvite as acceptInviteRequest,
  getAuthSession,
  loginGuest as loginGuestRequest,
  loginPassword,
  logout as logoutRequest,
  logoutAll as logoutAllRequest,
  verifyTotp as verifyTotpRequest,
} from "@/features/auth/api";
import { resolveDisclosureTier, type DisclosureTier } from "@/features/auth/disclosure";
import { rememberLastUsername } from "@/features/auth/last-username";
import {
  LoginHintSchema,
  type AccessSummary,
  type AuthSession,
  type AuthSessionUser,
  type DashboardAuthMode,
  type DashboardRole,
  type InviteAcceptRequest,
  type LoginHint,
  type Permission,
  type PermissionScope,
  type StepUpState,
} from "@/features/auth/schemas";

// Track in-flight password logins independently from session-read generations so
// a superseded login always releases its own guard without clearing a newer login.
let activeAdminLoginCount = 0;
// Monotonic version of auth state transitions; `confirmedSessionVersion` records
// the latest `authStateVersion` whose response actually applied a server session,
// and `inFlightMutationGeneration` tracks only the *current* explicit mutation so
// an older superseded login never blocks a newer logout's own post-logout refresh.
let authStateVersion = 0;
let confirmedSessionVersion = -1;
let activeMutationGeneration = 0;
let inFlightMutationGeneration: number | null = null;

type AuthState = {
  passwordRequired: boolean;
  /** An active account holds a password; drives the Password card, unlike `passwordRequired`. */
  localPasswordConfigured: boolean;
  authenticated: boolean;
  totpRequiredOnLogin: boolean;
  totpConfigured: boolean;
  bootstrapRequired: boolean;
  bootstrapTokenConfigured: boolean;
  authMode: DashboardAuthMode;
  passwordManagementEnabled: boolean;
  passwordSessionActive: boolean;
  role: DashboardRole;
  permissions: string[];
  guestAccessEnabled: boolean;
  guestPasswordRequired: boolean;
  canWrite: boolean;
  user: AuthSessionUser | null;
  mustChangePassword: boolean;
  totpEnrollmentRequired: boolean;
  loginHint: LoginHint;
  accessSummary: AccessSummary | null;
  /** Role ids this account may hand out (`assignable_role_ids`); empty without `users:manage`. */
  assignableRoleIds: string[];
  /** Recent re-verification and the factors the account can re-verify with; `null` without an account. */
  stepUp: StepUpState | null;
  /** This session belongs to a break-glass account; the header shows the emergency indicator. */
  breakGlassSession: boolean;
  tier: DisclosureTier;
  adminLoginRequested: boolean;
  loading: boolean;
  initialized: boolean;
  error: string | null;
  refreshSession: () => Promise<AuthSession>;
  login: (password: string, username?: string) => Promise<AuthSession>;
  loginGuest: (password?: string) => Promise<AuthSession>;
  /** Public invite acceptance; the response is the new account's session. */
  acceptInvite: (payload: InviteAcceptRequest) => Promise<AuthSession>;
  startAdminLogin: () => void;
  logout: () => Promise<void>;
  logoutEverywhere: () => Promise<void>;
  verifyTotp: (code: string) => Promise<AuthSession>;
  clearError: () => void;
  /** True when the session grants `permission` at any scope (`all` or `own`). */
  can: (permission: Permission) => boolean;
  /** The granted scope for `permission`, or `null` when it is not granted. */
  scope: (permission: Permission) => PermissionScope | null;
};

const DEFAULT_LOGIN_HINT: LoginHint = LoginHintSchema.parse({});

// The store starts (and is reset on logout) with the least privilege the
// backend can grant, so nothing renders admin controls before the session
// response says so.
const LEAST_PRIVILEGE_ACCESS: Pick<
  AuthState,
  | "role"
  | "permissions"
  | "canWrite"
  | "user"
  | "accessSummary"
  | "assignableRoleIds"
  | "stepUp"
  | "breakGlassSession"
  | "tier"
  | "mustChangePassword"
  | "totpEnrollmentRequired"
> = {
  role: "guest",
  permissions: [],
  canWrite: false,
  user: null,
  accessSummary: null,
  assignableRoleIds: [],
  stepUp: null,
  breakGlassSession: false,
  tier: "individual",
  mustChangePassword: false,
  totpEnrollmentRequired: false,
};

export function grantedScope(permissions: readonly string[], permission: Permission): PermissionScope | null {
  if (permissions.includes(`${permission}:all`)) {
    return "all";
  }
  if (permissions.includes(`${permission}:own`)) {
    return "own";
  }
  return null;
}

export function hasPermission(permissions: readonly string[], permission: Permission): boolean {
  return grantedScope(permissions, permission) !== null;
}

/** Reactive form of `can(permission)`: re-renders when the session's grants change. */
export function usePermission(permission: Permission): boolean {
  return useAuthStore((state) => hasPermission(state.permissions, permission));
}

/** Reactive form of `scope(permission)`: returns `"all"`, `"own"`, or `null`. */
export function usePermissionScope(permission: Permission): PermissionScope | null {
  return useAuthStore((state) => grantedScope(state.permissions, permission));
}

export type DashboardAccessState = Pick<AuthState, "authenticated" | "role" | "user" | "permissions">;

/**
 * Single authorization fingerprint shared by dashboard query keys and cache
 * eviction. Uses the user's assigned role ID (falling back to coarse `role`
 * when no user row exists) plus every grant that changes `/api/dashboard/*`
 * or `/api/request-logs` responses (`api_keys:read`, `accounts:write`,
 * `accounts:read`, `dashboard:read`, `conversations:read`), so a same-user
 * role change or permission downgrade always isolates cache entries and
 * aborts/evicts in-flight fetches.
 */
export function dashboardAccessFingerprint(state: DashboardAccessState): string {
  const subject = state.user?.id ?? (state.authenticated ? `session:${state.role}` : "anon");
  const assignedRole = state.user?.role.id ?? state.role;
  const apiKeysRead = grantedScope(state.permissions, "api_keys:read") ?? "none";
  const accountsWrite = grantedScope(state.permissions, "accounts:write") ?? "none";
  const accountsRead = grantedScope(state.permissions, "accounts:read") ?? "none";
  const dashboardRead = grantedScope(state.permissions, "dashboard:read") ?? "none";
  const conversationsRead = grantedScope(state.permissions, "conversations:read") ?? "none";
  return [
    subject,
    assignedRole,
    state.role,
    `api_keys_read=${apiKeysRead}`,
    `accounts_write=${accountsWrite}`,
    `accounts_read=${accountsRead}`,
    `dashboard_read=${dashboardRead}`,
    `conversations_read=${conversationsRead}`,
  ].join("|");
}

function applySession(
  set: (next: Partial<AuthState>) => void,
  session: AuthSession,
  confirmedVersion: number,
): AuthSession {
  confirmedSessionVersion = confirmedVersion;
  set({
    passwordRequired: session.passwordRequired,
    localPasswordConfigured: session.localPasswordConfigured,
    authenticated: session.authenticated,
    totpRequiredOnLogin: session.totpRequiredOnLogin,
    totpConfigured: session.totpConfigured,
    bootstrapRequired: session.bootstrapRequired ?? false,
    bootstrapTokenConfigured: session.bootstrapTokenConfigured ?? false,
    authMode: session.authMode,
    passwordManagementEnabled: session.passwordManagementEnabled,
    passwordSessionActive: session.passwordSessionActive,
    role: session.role,
    permissions: session.permissions,
    guestAccessEnabled: session.guestAccessEnabled,
    guestPasswordRequired: session.guestPasswordRequired,
    canWrite: session.permissions.includes("write"),
    user: session.user ?? null,
    mustChangePassword: session.mustChangePassword ?? false,
    totpEnrollmentRequired: session.totpEnrollmentRequired ?? false,
    loginHint: session.login ?? DEFAULT_LOGIN_HINT,
    accessSummary: session.accessSummary ?? null,
    assignableRoleIds: session.assignableRoleIds,
    stepUp: session.stepUp ?? null,
    breakGlassSession: session.breakGlassSession ?? false,
    tier: resolveDisclosureTier(session.accessSummary ?? null, session.user ?? null),
    adminLoginRequested: false,
    initialized: true,
    error: null,
  });
  return session;
}

/**
 * Returns true only when the latest authoritative session read/mutation has
 * completed (no newer read or mutation is pending, failed, or superseded) and
 * confirmed an unauthenticated session on this device.
 */
export function isLocalSignOutConfirmed(): boolean {
  const state = useAuthStore.getState();
  return (
    inFlightMutationGeneration === null &&
    confirmedSessionVersion === authStateVersion &&
    !state.loading &&
    !state.authenticated &&
    state.user === null &&
    state.error === null
  );
}

export const useAuthStore = create<AuthState>((set, get) => ({
  passwordRequired: false,
  localPasswordConfigured: false,
  authenticated: false,
  totpRequiredOnLogin: false,
  totpConfigured: false,
  bootstrapRequired: false,
  bootstrapTokenConfigured: false,
  authMode: "standard",
  passwordManagementEnabled: true,
  passwordSessionActive: false,
  ...LEAST_PRIVILEGE_ACCESS,
  guestAccessEnabled: false,
  guestPasswordRequired: false,
  loginHint: DEFAULT_LOGIN_HINT,
  adminLoginRequested: false,
  loading: false,
  initialized: false,
  error: null,
  refreshSession: async () => {
    // A current session mutation (e.g. logout/login) in flight owns the next session
    // state; passive reads started during it must not supersede it or apply stale reads.
    if (inFlightMutationGeneration !== null) {
      return getAuthSession();
    }
    const opGen = ++authStateVersion;
    set({ loading: true, error: null });
    try {
      const session = await getAuthSession();
      if (opGen !== authStateVersion || inFlightMutationGeneration !== null) {
        return session;
      }
      return applySession(set, session, opGen);
    } catch (error) {
      if (opGen === authStateVersion && inFlightMutationGeneration === null) {
        set({
          error: error instanceof Error ? error.message : "Failed to refresh session",
        });
      }
      throw error;
    } finally {
      if (opGen === authStateVersion && inFlightMutationGeneration === null) {
        set({ loading: false, initialized: true });
      }
    }
  },
  login: async (password, username) => {
    const mutGen = ++authStateVersion;
    activeMutationGeneration = mutGen;
    inFlightMutationGeneration = mutGen;
    activeAdminLoginCount += 1;
    set({ loading: true, error: null });
    try {
      const session = await loginPassword(username ? { username, password } : { password });
      if (mutGen !== activeMutationGeneration) {
        return session;
      }
      // Remember what was typed, not the resolved account: a single-account
      // install signs in without a username and must keep its password-only
      // form. An install that has come back to one account answers `hidden`,
      // and the remembered name is dropped then even if one was typed -- the
      // form reveals itself while a name is remembered, so keeping it would
      // pin a username box on an install that no longer needs one (P5).
      const hint = session.login ?? DEFAULT_LOGIN_HINT;
      rememberLastUsername(hint.usernameField === "hidden" ? undefined : username);
      return applySession(set, session, mutGen);
    } catch (error) {
      if (mutGen === activeMutationGeneration) {
        const shouldKeepAdminLogin =
          useAuthStore.getState().adminLoginRequested ||
          (error instanceof ApiError && error.status === 401);
        set({
          error: error instanceof Error ? error.message : "Login failed",
          adminLoginRequested: shouldKeepAdminLogin,
        });
      }
      throw error;
    } finally {
      activeAdminLoginCount = Math.max(0, activeAdminLoginCount - 1);
      if (inFlightMutationGeneration === mutGen) {
        inFlightMutationGeneration = null;
      }
      if (mutGen === activeMutationGeneration && mutGen === authStateVersion) {
        set({ loading: false, initialized: true });
      }
    }
  },
  loginGuest: async (password) => {
    const mutGen = ++authStateVersion;
    activeMutationGeneration = mutGen;
    inFlightMutationGeneration = mutGen;
    set({ loading: true, error: null });
    try {
      const session = await loginGuestRequest(password ? { password } : {});
      if (mutGen !== activeMutationGeneration) {
        return session;
      }
      return applySession(set, session, mutGen);
    } catch (error) {
      if (mutGen === activeMutationGeneration) {
        set({
          error: error instanceof Error ? error.message : "Guest login failed",
        });
      }
      throw error;
    } finally {
      if (inFlightMutationGeneration === mutGen) {
        inFlightMutationGeneration = null;
      }
      if (mutGen === activeMutationGeneration && mutGen === authStateVersion) {
        set({ loading: false, initialized: true });
      }
    }
  },
  acceptInvite: async (payload) => {
    const mutGen = ++authStateVersion;
    activeMutationGeneration = mutGen;
    inFlightMutationGeneration = mutGen;
    set({ loading: true, error: null });
    try {
      const session = await acceptInviteRequest(payload);
      if (mutGen !== activeMutationGeneration) {
        return session;
      }
      return applySession(set, session, mutGen);
    } finally {
      if (inFlightMutationGeneration === mutGen) {
        inFlightMutationGeneration = null;
      }
      if (mutGen === activeMutationGeneration && mutGen === authStateVersion) {
        set({ loading: false, initialized: true });
      }
    }
  },
  startAdminLogin: () => {
    set({ adminLoginRequested: true, error: null });
  },
  logout: async () => {
    await signOut(set, logoutRequest);
  },
  logoutEverywhere: async () => {
    await signOut(set, logoutAllRequest);
  },
  verifyTotp: async (code) => {
    const mutGen = ++authStateVersion;
    activeMutationGeneration = mutGen;
    inFlightMutationGeneration = mutGen;
    set({ loading: true, error: null });
    try {
      const session = await verifyTotpRequest({ code });
      if (mutGen !== activeMutationGeneration) {
        return session;
      }
      return applySession(set, session, mutGen);
    } catch (error) {
      if (mutGen === activeMutationGeneration) {
        set({
          error: error instanceof Error ? error.message : "TOTP verification failed",
        });
      }
      throw error;
    } finally {
      if (inFlightMutationGeneration === mutGen) {
        inFlightMutationGeneration = null;
      }
      if (mutGen === activeMutationGeneration && mutGen === authStateVersion) {
        set({ loading: false, initialized: true });
      }
    }
  },
  clearError: () => {
    set({ error: null });
  },
  can: (permission) => hasPermission(get().permissions, permission),
  scope: (permission) => grantedScope(get().permissions, permission),
}));

function resetToLeastPrivilege(set: (next: Partial<AuthState>) => void): void {
  confirmedSessionVersion = -1;
  set({
    authenticated: false,
    totpRequiredOnLogin: false,
    bootstrapRequired: false,
    bootstrapTokenConfigured: false,
    authMode: "standard",
    passwordManagementEnabled: true,
    ...LEAST_PRIVILEGE_ACCESS,
    adminLoginRequested: false,
  });
}

async function signOut(set: (next: Partial<AuthState>) => void, request: () => Promise<unknown>): Promise<void> {
  const mutGen = ++authStateVersion;
  activeMutationGeneration = mutGen;
  inFlightMutationGeneration = mutGen;
  set({ loading: true, error: null });
  try {
    await request();
    if (mutGen !== activeMutationGeneration) {
      return;
    }
    resetToLeastPrivilege(set);
    if (inFlightMutationGeneration === mutGen) {
      inFlightMutationGeneration = null;
    }
    await useAuthStore.getState().refreshSession();
  } catch (error) {
    // An authoritative 401 from logout/logout-all means the current session is
    // already expired: clear local access and resync with the server, while
    // rethrowing so callers still report that other devices may not be signed out.
    if (mutGen === activeMutationGeneration && error instanceof ApiError && error.status === 401) {
      resetToLeastPrivilege(set);
      if (inFlightMutationGeneration === mutGen) {
        inFlightMutationGeneration = null;
      }
      await useAuthStore
        .getState()
        .refreshSession()
        .catch(() => undefined);
    }
    throw error;
  } finally {
    if (inFlightMutationGeneration === mutGen) {
      inFlightMutationGeneration = null;
    }
    if (mutGen === activeMutationGeneration && mutGen === authStateVersion) {
      set({ loading: false });
    }
  }
}

setUnauthorizedHandler(() => {
  if (activeAdminLoginCount > 0 || useAuthStore.getState().adminLoginRequested) {
    useAuthStore.setState({ initialized: true });
    return;
  }
  if (inFlightMutationGeneration !== null) {
    return;
  }

  activeMutationGeneration = ++authStateVersion;
  confirmedSessionVersion = -1;
  // Least privilege until the follow-up refresh settles; `initialized: false`
  // keeps the gate on its spinner instead of flashing a frame nobody may see.
  useAuthStore.setState((state) => ({
    ...state,
    authenticated: false,
    ...LEAST_PRIVILEGE_ACCESS,
    role: state.guestAccessEnabled ? "guest" : state.role,
    adminLoginRequested: false,
    initialized: false,
    error: null,
  }));
  void useAuthStore.getState().refreshSession().catch(() => undefined);
});
