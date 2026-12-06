import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { BrowserRouter } from "react-router-dom";
import { toast } from "sonner";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccountMenu } from "@/components/layout/account-menu";
import { Toaster } from "@/components/ui/sonner";
import type { DashboardRole, DashboardUser } from "@/features/access/api";
import type { useAccessMutations } from "@/features/access/hooks";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import { PeopleRowActions } from "@/features/settings/components/access/people-row-actions";
import { ADMIN_PERMISSIONS, createDashboardAuthSession } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";

const SIGNED_IN_USER = {
  id: "u-self-1",
  username: "alice",
  displayName: "Alice",
  role: { id: "r-admin", slug: "admin", name: "Admin", kind: "preset" as const },
};

const DASHBOARD_ADMIN_ROLE: DashboardRole = {
  ...SIGNED_IN_USER.role,
  description: null,
  locked: true,
  assignableToUsers: true,
  grants: [],
  usersCount: 1,
};

const DASHBOARD_SELF_ROW: DashboardUser = {
  id: SIGNED_IN_USER.id,
  username: SIGNED_IN_USER.username,
  displayName: SIGNED_IN_USER.displayName,
  email: null,
  status: "active",
  role: SIGNED_IN_USER.role,
  roleSource: "manual",
  isBreakGlass: false,
  totpConfigured: false,
  hasPassword: true,
  createdAt: "2026-01-01T00:00:00Z",
  lastLoginAt: "2026-01-02T00:00:00Z",
  pendingInvite: null,
};

const EXPECTED_WARNING =
  "You’re signed out on this device. Sign-out on other devices could not be confirmed.";
const EXPECTED_NOT_COMPLETED =
  "Sign-out was not completed. You may still be signed in on this or other devices.";

function seedSignedInAdmin() {
  useAuthStore.setState({
    authenticated: true,
    initialized: true,
    passwordRequired: true,
    passwordManagementEnabled: true,
    passwordSessionActive: true,
    role: "admin",
    permissions: ADMIN_PERMISSIONS,
    canWrite: true,
    user: SIGNED_IN_USER,
    adminLoginRequested: false,
    loading: false,
    error: null,
  });
}

function installExpiredLogoutAllHandlers() {
  server.use(
    http.post("/api/dashboard-auth/logout-all", () =>
      HttpResponse.json(
        { error: { code: "unauthorized", message: "Session expired" } },
        { status: 401 },
      ),
    ),
    http.get("/api/dashboard-auth/session", () =>
      HttpResponse.json(
        createDashboardAuthSession({
          authenticated: false,
          passwordSessionActive: false,
          role: "guest",
          permissions: [],
          user: null,
        }),
      ),
    ),
  );
}

describe("logoutEverywhere UI entry points on 401 expiry", () => {
  afterEach(() => {
    toast.dismiss();
    useAuthStore.setState({
      authenticated: false,
      initialized: true,
      authMode: "standard",
      passwordSessionActive: false,
      role: "guest",
      permissions: [],
      canWrite: false,
      user: null,
      loading: false,
      error: null,
    });
  });

  it("AccountMenu handles 401 without unhandled rejection and shows a warning surviving local sign-out", async () => {
    const user = userEvent.setup();
    const unhandled: unknown[] = [];
    const onUnhandled = (event: PromiseRejectionEvent) => {
      unhandled.push(event.reason);
    };
    window.addEventListener("unhandledrejection", onUnhandled);
    seedSignedInAdmin();
    installExpiredLogoutAllHandlers();

    const rendered = render(
      <BrowserRouter>
        <Toaster richColors />
        <AccountMenu />
      </BrowserRouter>,
    );

    try {
      await user.click(screen.getByRole("button", { name: /alice/i }));
      await user.click(await screen.findByRole("menuitem", { name: "Log out everywhere" }));

      expect(await screen.findByText(EXPECTED_WARNING)).toBeInTheDocument();
      await waitFor(() => {
        expect(useAuthStore.getState().authenticated).toBe(false);
        expect(useAuthStore.getState().user).toBeNull();
      });
      // AccountMenu unmounted on sign-out, while the root Toaster warning survived
      expect(screen.queryByRole("button", { name: /alice/i })).not.toBeInTheDocument();
      expect(screen.getByText(EXPECTED_WARNING)).toBeInTheDocument();
      expect(unhandled).toEqual([]);
    } finally {
      window.removeEventListener("unhandledrejection", onUnhandled);
      rendered.unmount();
    }
  });

  it("PeopleRowActions (self row) handles 401 without unhandled rejection and shows a warning surviving sign-out", async () => {
    const user = userEvent.setup();
    const unhandled: unknown[] = [];
    const onUnhandled = (event: PromiseRejectionEvent) => {
      unhandled.push(event.reason);
    };
    window.addEventListener("unhandledrejection", onUnhandled);
    seedSignedInAdmin();
    installExpiredLogoutAllHandlers();

    const stubMutations = {
      busy: false,
      updateUser: { mutateAsync: vi.fn() },
      deleteUser: { mutateAsync: vi.fn() },
      revokeSessions: { mutateAsync: vi.fn() },
      resetTotp: { mutateAsync: vi.fn() },
      reissue: { mutateAsync: vi.fn() },
      revoke: { mutateAsync: vi.fn() },
    } as unknown as ReturnType<typeof useAccessMutations>;

    const rendered = render(
      <BrowserRouter>
        <Toaster richColors />
        <PeopleRowActions
          user={DASHBOARD_SELF_ROW}
          isSelf={true}
          roles={[DASHBOARD_ADMIN_ROLE]}
          assignableRoleIds={[]}
          mutations={stubMutations}
          onIssued={vi.fn()}
        />
      </BrowserRouter>,
    );

    try {
      await user.click(screen.getByRole("button", { name: /actions for alice/i }));
      await user.click(await screen.findByRole("menuitem", { name: "Log out everywhere" }));

      expect(await screen.findByText(EXPECTED_WARNING)).toBeInTheDocument();
      await waitFor(() => {
        expect(useAuthStore.getState().authenticated).toBe(false);
        expect(useAuthStore.getState().user).toBeNull();
      });
      expect(screen.getByText(EXPECTED_WARNING)).toBeInTheDocument();
      expect(unhandled).toEqual([]);
    } finally {
      window.removeEventListener("unhandledrejection", onUnhandled);
      rendered.unmount();
    }
  });

  it("does not claim local sign-out when logout-all 401 leaves a trusted-header user authenticated", async () => {
    const user = userEvent.setup();
    const unhandled: unknown[] = [];
    const onUnhandled = (event: PromiseRejectionEvent) => {
      unhandled.push(event.reason);
    };
    window.addEventListener("unhandledrejection", onUnhandled);
    seedSignedInAdmin();
    useAuthStore.setState({ authMode: "trusted_header", passwordSessionActive: false });
    server.use(
      http.post("/api/dashboard-auth/logout-all", () =>
        HttpResponse.json(
          { error: { code: "unauthorized", message: "Authentication is required" } },
          { status: 401 },
        ),
      ),
      http.get("/api/dashboard-auth/session", () =>
        HttpResponse.json(
          createDashboardAuthSession({
            authenticated: true,
            authMode: "trusted_header",
            passwordSessionActive: false,
            role: "admin",
            permissions: ADMIN_PERMISSIONS,
            user: SIGNED_IN_USER,
          }),
        ),
      ),
    );

    const rendered = render(
      <BrowserRouter>
        <Toaster richColors />
        <AccountMenu />
      </BrowserRouter>,
    );

    try {
      await user.click(screen.getByRole("button", { name: /alice/i }));
      await user.click(await screen.findByRole("menuitem", { name: "Log out everywhere" }));

      expect(await screen.findByText(EXPECTED_NOT_COMPLETED)).toBeInTheDocument();
      expect(screen.queryByText(EXPECTED_WARNING)).not.toBeInTheDocument();
      await waitFor(() => {
        expect(useAuthStore.getState().authenticated).toBe(true);
        expect(useAuthStore.getState().authMode).toBe("trusted_header");
        expect(useAuthStore.getState().user?.id).toBe(SIGNED_IN_USER.id);
      });
      expect(screen.getByRole("button", { name: /alice/i })).toBeInTheDocument();
      expect(unhandled).toEqual([]);
    } finally {
      window.removeEventListener("unhandledrejection", onUnhandled);
      rendered.unmount();
    }
  });

  it("does not claim local sign-out when the follow-up session refresh fails after logout-all 401", async () => {
    const user = userEvent.setup();
    const unhandled: unknown[] = [];
    const onUnhandled = (event: PromiseRejectionEvent) => {
      unhandled.push(event.reason);
    };
    window.addEventListener("unhandledrejection", onUnhandled);
    seedSignedInAdmin();
    server.use(
      http.post("/api/dashboard-auth/logout-all", () =>
        HttpResponse.json(
          { error: { code: "unauthorized", message: "Session expired" } },
          { status: 401 },
        ),
      ),
      http.get("/api/dashboard-auth/session", () =>
        HttpResponse.json(
          { error: { code: "upstream_error", message: "Session check failed" } },
          { status: 500 },
        ),
      ),
    );

    const rendered = render(
      <BrowserRouter>
        <Toaster richColors />
        <AccountMenu />
      </BrowserRouter>,
    );

    try {
      await user.click(screen.getByRole("button", { name: /alice/i }));
      await user.click(await screen.findByRole("menuitem", { name: "Log out everywhere" }));

      expect(await screen.findByText(EXPECTED_NOT_COMPLETED)).toBeInTheDocument();
      expect(screen.queryByText(EXPECTED_WARNING)).not.toBeInTheDocument();
      expect(useAuthStore.getState().error).not.toBeNull();
      expect(unhandled).toEqual([]);
    } finally {
      window.removeEventListener("unhandledrejection", onUnhandled);
      rendered.unmount();
    }
  });

  it("does not claim local sign-out when logout-all 401 session refresh is superseded by an overlapping read", async () => {
    const user = userEvent.setup();
    const unhandled: unknown[] = [];
    const onUnhandled = (event: PromiseRejectionEvent) => {
      unhandled.push(event.reason);
    };
    window.addEventListener("unhandledrejection", onUnhandled);
    seedSignedInAdmin();
    useAuthStore.setState({ authMode: "trusted_header", passwordSessionActive: false });

    let sessionCall = 0;
    const deferred: { releaseRead1: (() => void) | null; releaseRead2: (() => void) | null } = {
      releaseRead1: null,
      releaseRead2: null,
    };
    const trustedHeaderSession = createDashboardAuthSession({
      authenticated: true,
      authMode: "trusted_header",
      passwordSessionActive: false,
      role: "admin",
      permissions: ADMIN_PERMISSIONS,
      user: SIGNED_IN_USER,
    });

    server.use(
      http.post("/api/dashboard-auth/logout-all", () =>
        HttpResponse.json(
          { error: { code: "unauthorized", message: "Authentication is required" } },
          { status: 401 },
        ),
      ),
      http.get("/api/dashboard-auth/session", async () => {
        sessionCall += 1;
        if (sessionCall === 1) {
          await new Promise<void>((resolve) => {
            deferred.releaseRead1 = resolve;
          });
          return HttpResponse.json(trustedHeaderSession);
        }
        await new Promise<void>((resolve) => {
          deferred.releaseRead2 = resolve;
        });
        return HttpResponse.json(trustedHeaderSession);
      }),
    );

    const rendered = render(
      <BrowserRouter>
        <Toaster richColors />
        <AccountMenu />
      </BrowserRouter>,
    );

    try {
      await user.click(screen.getByRole("button", { name: /alice/i }));
      await user.click(await screen.findByRole("menuitem", { name: "Log out everywhere" }));

      // Wait until logout-all's post-401 session read (#1) is in flight
      await waitFor(() => expect(deferred.releaseRead1).not.toBeNull());

      // Start an overlapping session read (#2) that supersedes read #1 while store is still in temporary least-privilege state
      const read2Promise = useAuthStore.getState().refreshSession();
      await waitFor(() => expect(deferred.releaseRead2).not.toBeNull());

      // Complete superseded read #1 FIRST while read #2 is still pending:
      // must NOT emit the local-sign-out warning!
      deferred.releaseRead1?.();
      expect(await screen.findByText(EXPECTED_NOT_COMPLETED)).toBeInTheDocument();
      expect(screen.queryByText(EXPECTED_WARNING)).not.toBeInTheDocument();

      // Complete authoritative read #2 -> device remains authenticated under trusted_header
      deferred.releaseRead2?.();
      await read2Promise;
      await waitFor(() => {
        expect(useAuthStore.getState().authenticated).toBe(true);
        expect(useAuthStore.getState().authMode).toBe("trusted_header");
        expect(useAuthStore.getState().user?.id).toBe(SIGNED_IN_USER.id);
      });
      expect(screen.queryByText(EXPECTED_WARNING)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: /alice/i })).toBeInTheDocument();
      expect(unhandled).toEqual([]);
    } finally {
      window.removeEventListener("unhandledrejection", onUnhandled);
      rendered.unmount();
    }
  });
});
