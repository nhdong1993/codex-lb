import { act, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { SettingsPage } from "@/features/settings/components/settings-page";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import type { DashboardSettings } from "@/features/settings/schemas";
import { createDashboardSettings } from "@/test/mocks/factories";

const useSettingsMock = vi.fn();
const useAccountsMock = vi.fn();
const useUpstreamProxyAdminMock = vi.fn();
const routingSettingsMock = vi.fn();
const upstreamProxySettingsMock = vi.fn();
const importSettingsMock = vi.fn();
const guestAccessSettingsMock = vi.fn();
const apiKeysSectionMock = vi.fn();
const firewallSectionMock = vi.fn();
const quotaPlannerSectionMock = vi.fn();
const stickySessionsSectionMock = vi.fn();
const modelSourcesSettingsMock = vi.fn();
const dataRetentionSettingsMock = vi.fn();
const upstreamTimeoutSettingsMock = vi.fn();
const telemetrySettingsMock = vi.fn();

vi.mock("@/features/settings/hooks/use-settings", () => ({
  useSettings: () => useSettingsMock(),
  useUpstreamProxyAdmin: () => useUpstreamProxyAdminMock(),
}));

vi.mock("@/features/accounts/hooks/use-accounts", () => ({
  useAccounts: () => useAccountsMock(),
}));

vi.mock("@/features/settings/components/settings-skeleton", () => ({
  SettingsSkeleton: () => <div data-testid="settings-skeleton" />,
}));

vi.mock("@/features/settings/components/appearance-settings", () => ({
  AppearanceSettings: () => <div>Appearance Settings</div>,
}));

vi.mock("@/features/settings/components/routing-settings", () => ({
  RoutingSettings: (props: unknown) => {
    routingSettingsMock(props);
    return <div>Routing Settings</div>;
  },
}));

vi.mock("@/features/settings/components/upstream-proxy-settings", () => ({
  UpstreamProxySettings: (props: unknown) => {
    upstreamProxySettingsMock(props);
    return <div>Upstream Proxy Settings</div>;
  },
}));

vi.mock("@/features/settings/components/import-settings", () => ({
  ImportSettings: (props: unknown) => {
    importSettingsMock(props);
    return <div>Import Settings</div>;
  },
}));

vi.mock("@/features/settings/components/guest-access-settings", () => ({
  GuestAccessSettings: (props: unknown) => {
    guestAccessSettingsMock(props);
    return <div>Guest Access Settings</div>;
  },
}));

vi.mock("@/features/settings/components/password-settings", () => ({
  PasswordSettings: () => <div>Password Settings</div>,
}));

vi.mock("@/features/settings/components/session-settings", () => ({
  SessionSettings: () => <div>Session Settings</div>,
}));

vi.mock("@/features/settings/components/totp-settings", () => ({
  TotpSettings: () => <div>TOTP Settings</div>,
}));

vi.mock("@/features/settings/components/resilience-settings", () => ({
  ResilienceSettings: () => <div>Resilience Settings</div>,
}));

vi.mock("@/features/settings/components/data-retention-settings", () => ({
  DataRetentionSettings: (props: unknown) => {
    dataRetentionSettingsMock(props);
    return <div>Data Retention Settings</div>;
  },
}));

vi.mock("@/features/settings/components/upstream-timeout-settings", () => ({
  UpstreamTimeoutSettings: (props: unknown) => {
    upstreamTimeoutSettingsMock(props);
    return <div>Upstream Timeout Settings</div>;
  },
}));

vi.mock("@/features/settings/components/telemetry-settings", () => ({
  TelemetrySettings: (props: unknown) => {
    telemetrySettingsMock(props);
    return <div>Telemetry Settings</div>;
  },
}));

vi.mock("@/features/api-keys/components/api-keys-section", () => ({
  ApiKeysSection: (props: unknown) => {
    apiKeysSectionMock(props);
    return <div>API Keys Section</div>;
  },
}));

vi.mock("@/features/firewall/components/firewall-section", () => ({
  FirewallSection: (props: unknown) => {
    firewallSectionMock(props);
    return <div>Firewall Section</div>;
  },
}));

vi.mock("@/features/quota-planner/components/quota-planner-section", () => ({
  QuotaPlannerSection: (props: unknown) => {
    quotaPlannerSectionMock(props);
    return <div>Quota Planner Section</div>;
  },
}));

vi.mock("@/features/sticky-sessions/components/sticky-sessions-section", () => ({
  StickySessionsSection: (props: unknown) => {
    stickySessionsSectionMock(props);
    return <div>Sticky Sessions Section</div>;
  },
}));

vi.mock("@/features/model-sources/components/model-sources-settings", () => ({
  ModelSourcesSettings: (props: unknown) => {
    modelSourcesSettingsMock(props);
    return <div>Model Sources Settings</div>;
  },
}));

type SettingsQueryState = {
  data: DashboardSettings | undefined;
  error: unknown;
  isPending: boolean;
  isFetching: boolean;
  refetch: Mock;
};

describe("SettingsPage", () => {
  const settings = createDashboardSettings();
  const upstreamAdmin = { endpoints: [], pools: [], bindings: [], routingEnabled: false, defaultPoolId: null };

  function mockSettingsQuery(settingsQuery: SettingsQueryState) {
    useSettingsMock.mockReturnValue({
      settingsQuery,
      updateSettingsMutation: {
        isPending: false,
        error: null,
        mutateAsync: vi.fn().mockResolvedValue(undefined),
      },
    });
  }

  beforeEach(() => {
    useAuthStore.setState({
      authMode: "standard",
      passwordManagementEnabled: true,
      passwordSessionActive: false,
      canWrite: true,
    });

    mockSettingsQuery({
      data: settings,
      error: null,
      isPending: false,
      isFetching: false,
      refetch: vi.fn().mockResolvedValue(undefined),
    });
    useAccountsMock.mockReturnValue({
      accountsQuery: {
        data: [],
        isLoading: false,
      },
    });
    useUpstreamProxyAdminMock.mockReturnValue({
      upstreamProxyQuery: {
        data: upstreamAdmin,
        error: null,
      },
      createEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      createPoolMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      addPoolMemberMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      testEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
    });

    routingSettingsMock.mockReset();
    upstreamProxySettingsMock.mockReset();
    importSettingsMock.mockReset();
    guestAccessSettingsMock.mockReset();
    apiKeysSectionMock.mockReset();
    firewallSectionMock.mockReset();
    quotaPlannerSectionMock.mockReset();
    stickySessionsSectionMock.mockReset();
    modelSourcesSettingsMock.mockReset();
    dataRetentionSettingsMock.mockReset();
    telemetrySettingsMock.mockReset();
  });

  function renderSettings(initialEntry = "/settings") {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const renderTree = () => (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[initialEntry]}>
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>
    );
    const rendered = render(renderTree());
    return {
      ...rendered,
      rerenderSettings: () => {
        rendered.rerender(renderTree());
      },
    };
  }

  async function openSection(name: string) {
    const user = userEvent.setup({ delay: null });
    await user.click(screen.getByRole("link", { name }));
  }

  it("opens General and leaves every other section unmounted", () => {
    renderSettings();

    expect(screen.getByRole("link", { name: "General" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByText("Appearance Settings")).toBeInTheDocument();
    expect(screen.getByText("Import Settings")).toBeInTheDocument();
    expect(screen.getByText("Telemetry Settings")).toBeInTheDocument();

    expect(apiKeysSectionMock).not.toHaveBeenCalled();
    expect(guestAccessSettingsMock).not.toHaveBeenCalled();
    expect(routingSettingsMock).not.toHaveBeenCalled();
    expect(upstreamProxySettingsMock).not.toHaveBeenCalled();
    expect(modelSourcesSettingsMock).not.toHaveBeenCalled();
    expect(firewallSectionMock).not.toHaveBeenCalled();
    expect(quotaPlannerSectionMock).not.toHaveBeenCalled();
    expect(stickySessionsSectionMock).not.toHaveBeenCalled();
    expect(dataRetentionSettingsMock).not.toHaveBeenCalled();
  });

  it.each([
    ["Routing", ["Routing Settings"]],
    ["Reliability", ["Resilience Settings", "Upstream Timeout Settings"]],
    ["Network", ["Firewall Section", "Upstream Proxy Settings"]],
    ["Models", ["Model Sources Settings"]],
    ["Quota planner", ["Quota Planner Section"]],
    ["Sessions", ["Sticky Sessions Section"]],
    ["Data", ["Data Retention Settings"]],
    ["API keys", ["API Keys Section"]],
    ["Access", ["Guest Access Settings", "Password Settings", "Session Settings"]],
  ])("shows only the %s cards after one click", async (name, cards) => {
    renderSettings();

    await openSection(name);

    expect(screen.getByRole("link", { name })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "General" })).not.toHaveAttribute("aria-current");
    for (const card of cards) {
      expect(screen.getByText(card)).toBeVisible();
    }
    // General was visited, so it is still mounted, but hidden.
    expect(screen.getByText("Appearance Settings")).not.toBeVisible();
  });

  it.each([
    [true, true, true],
    [true, false, false],
    // The password session can outlive password management.
    [false, true, false],
  ])("with management %s and password session %s mounts TOTP: %s", async (management, session, mounted) => {
    useAuthStore.setState({ passwordManagementEnabled: management, passwordSessionActive: session });
    renderSettings("/settings?section=access");

    expect(await screen.findByText("Password Settings")).toBeVisible();
    expect(screen.queryAllByText("Session Settings")).toHaveLength(management ? 1 : 0);
    if (mounted) {
      expect(await screen.findByText("TOTP Settings")).toBeVisible();
    } else {
      expect(screen.queryByText("TOTP Settings")).not.toBeInTheDocument();
    }
  });

  it.each([
    ["an admin", [], true, true],
    ["a guest", null, false, false],
    ["a guest after an admin logged out", [], false, false],
    ["an older server", undefined, true, false],
  ])("offers app tags to %s: %s", (_who, clientAppTags, canWrite, shown) => {
    useAuthStore.setState({ canWrite });
    useSettingsMock.mockReturnValue({
      settingsQuery: { data: { ...createDashboardSettings(), clientAppTags }, error: null, refetch: vi.fn() },
      updateSettingsMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
    });
    renderSettings();

    expect(screen.queryByRole("button", { name: "Add app" }) !== null).toBe(shown);
  });

  it("reloads a guest's settings once the session can write", () => {
    const refetch = vi.fn();
    useSettingsMock.mockReturnValue({
      settingsQuery: { data: { ...createDashboardSettings(), clientAppTags: null }, error: null, refetch },
      updateSettingsMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
    });
    useAuthStore.setState({ canWrite: false });
    renderSettings();
    expect(refetch).not.toHaveBeenCalled();

    act(() => useAuthStore.setState({ canWrite: true }));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("falls back to General for an unknown or forbidden section", () => {
    const unknown = renderSettings("/settings?section=nope");
    expect(screen.getByText("Appearance Settings")).toBeVisible();
    unknown.unmount();

    useAuthStore.setState({ canWrite: false });
    renderSettings("/settings?section=access");
    expect(screen.getByText("Appearance Settings")).toBeVisible();
    expect(screen.queryByRole("link", { name: "Access" })).not.toBeInTheDocument();
    expect(guestAccessSettingsMock).not.toHaveBeenCalled();
  });

  it("drops Access when the session loses write access after visiting it", () => {
    renderSettings("/settings?section=access");
    expect(screen.getByText("Guest Access Settings")).toBeVisible();

    act(() => useAuthStore.setState({ canWrite: false }));

    expect(screen.queryByText("Guest Access Settings")).not.toBeInTheDocument();
    expect(screen.queryByText("Password Settings")).not.toBeInTheDocument();
    expect(screen.getByText("Appearance Settings")).toBeVisible();
  });

  it("shows Firewall alone while the upstream-proxy data is missing", () => {
    useUpstreamProxyAdminMock.mockReturnValue({
      ...useUpstreamProxyAdminMock(),
      upstreamProxyQuery: { data: undefined, error: null },
    });
    renderSettings("/settings?section=network");

    expect(screen.getByText("Firewall Section")).toBeVisible();
    expect(screen.queryByText("Upstream Proxy Settings")).not.toBeInTheDocument();
  });

  it("starts a newly chosen section at the top but leaves the position alone on Back", async () => {
    const scrollTo = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    function BackButton() {
      const navigate = useNavigate();
      return (
        <button type="button" onClick={() => void navigate(-1)}>
          back
        </button>
      );
    }
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/settings"]}>
          <BackButton />
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(scrollTo).not.toHaveBeenCalled();

    await openSection("Routing");
    expect(scrollTo).toHaveBeenCalledTimes(1);

    await userEvent.setup({ delay: null }).click(screen.getByRole("button", { name: "back" }));
    expect(screen.getByText("Appearance Settings")).toBeVisible();
    expect(scrollTo).toHaveBeenCalledTimes(1);
    scrollTo.mockRestore();
  });

  it("disables write-capable sections for read-only guests", async () => {
    useAuthStore.setState({ canWrite: false });

    renderSettings();

    expect(screen.getByText("You are viewing the dashboard with read-only guest access. Admin controls are disabled.")).toBeInTheDocument();
    expect(importSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(telemetrySettingsMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));

    for (const name of ["API keys", "Routing", "Reliability", "Network", "Models", "Quota planner", "Sessions", "Data"]) {
      await openSection(name);
    }

    expect(apiKeysSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(routingSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(upstreamProxySettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(modelSourcesSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(firewallSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(quotaPlannerSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(stickySessionsSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(dataRetentionSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(upstreamTimeoutSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
  });

  it("keeps guest access settings available for writable sessions", async () => {
    renderSettings("/settings?section=access");

    expect(screen.getByText("Guest Access Settings")).toBeInTheDocument();
    expect(guestAccessSettingsMock).toHaveBeenCalledWith(
      expect.objectContaining({
        settings,
        busy: false,
      }),
    );

    await openSection("Routing");

    expect(routingSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: false }));
  });

  it("shows an initial settings fetch error with retry", () => {
    mockSettingsQuery({
      data: undefined,
      error: new Error("load failed"),
      isPending: false,
      isFetching: false,
      refetch: vi.fn().mockResolvedValue(undefined),
    });

    renderSettings();

    expect(screen.getByRole("alert")).toHaveTextContent("load failed");
    expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
    expect(screen.queryByTestId("settings-skeleton")).not.toBeInTheDocument();
  });

  it("falls back to load-failure copy when the initial settings error has no message", () => {
    mockSettingsQuery({
      data: undefined,
      error: {},
      isPending: false,
      isFetching: false,
      refetch: vi.fn().mockResolvedValue(undefined),
    });

    renderSettings();

    expect(screen.getByRole("alert")).toHaveTextContent("Failed to load settings");
  });

  it("refetches settings when retry is activated after a failed initial load", async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    mockSettingsQuery({
      data: undefined,
      error: new Error("load failed"),
      isPending: false,
      isFetching: false,
      refetch,
    });
    renderSettings();

    await userEvent.setup({ delay: null }).click(screen.getByRole("button", { name: "Retry" }));

    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("keeps retry visible and disabled while the settings refetch is in flight", async () => {
    let finishRefetch: (() => void) | undefined;
    const refetch = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          finishRefetch = resolve;
        }),
    );
    mockSettingsQuery({
      data: undefined,
      error: new Error("load failed"),
      isPending: false,
      isFetching: false,
      refetch,
    });

    const rendered = renderSettings();
    await userEvent.setup({ delay: null }).click(screen.getByRole("button", { name: "Retry" }));
    mockSettingsQuery({
      data: undefined,
      error: null,
      isPending: true,
      isFetching: true,
      refetch,
    });
    rendered.rerenderSettings();

    expect(screen.getByRole("button", { name: "Retry" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("load failed");
    expect(screen.queryByTestId("settings-skeleton")).not.toBeInTheDocument();

    mockSettingsQuery({
      data: undefined,
      error: new Error("load failed"),
      isPending: false,
      isFetching: false,
      refetch,
    });
    expect(finishRefetch).toBeTypeOf("function");
    await act(async () => {
      finishRefetch?.();
    });
    rendered.rerenderSettings();

    expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  });

  it("keeps the skeleton while the first settings load is pending", () => {
    mockSettingsQuery({
      data: undefined,
      error: null,
      isPending: true,
      isFetching: true,
      refetch: vi.fn().mockResolvedValue(undefined),
    });

    renderSettings();

    expect(screen.getByTestId("settings-skeleton")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("keeps the settings form visible when a fetch error arrives with cached data", () => {
    mockSettingsQuery({
      data: settings,
      error: new Error("refresh failed"),
      isPending: false,
      isFetching: false,
      refetch: vi.fn().mockResolvedValue(undefined),
    });

    renderSettings();

    expect(screen.getByText("refresh failed")).toBeInTheDocument();
    expect(screen.getByText("Import Settings")).toBeInTheDocument();
    expect(screen.queryByTestId("settings-skeleton")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("opens Network on the legacy firewall link and Routing on the bare Advanced link", () => {
    const firewall = renderSettings("/settings?advanced=1#firewall");
    expect(screen.getByText("Firewall Section")).toBeVisible();
    expect(screen.getByRole("link", { name: "Network" })).toHaveAttribute("aria-current", "page");
    firewall.unmount();

    renderSettings("/settings?advanced=1");
    expect(screen.getByRole("link", { name: "Routing" })).toHaveAttribute("aria-current", "page");
  });
});
