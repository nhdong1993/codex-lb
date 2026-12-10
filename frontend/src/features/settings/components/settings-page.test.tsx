import { act, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { SettingsPage } from "@/features/settings/components/settings-page";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import type { DashboardSettings } from "@/features/settings/schemas";
import {
  ADMIN_PERMISSIONS,
  OPERATOR_PERMISSIONS,
  VIEWER_PERMISSIONS,
  createDashboardSettings,
  createSessionUser,
  createUpstreamProxyAdmin,
} from "@/test/mocks/factories";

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
  useUpstreamProxyAdmin: (options: unknown) => useUpstreamProxyAdminMock(options),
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

vi.mock("@/features/settings/components/resilience-settings", () => ({
  ResilienceSettings: () => <div>Resilience Settings</div>,
}));

vi.mock("@/features/settings/components/session-bridge-settings", () => ({
  SessionBridgeSettings: () => <div>Session Bridge Settings</div>,
}));

vi.mock("@/features/settings/components/model-catalogue-settings", () => ({
  ModelCatalogueSettings: () => <div>Model Catalogue Settings</div>,
}));

vi.mock("@/features/settings/components/background-jobs-settings", () => ({
  BackgroundJobsSettings: () => <div>Background Jobs Settings</div>,
}));

vi.mock("@/features/settings/components/totp-settings", () => ({
  TotpSettings: () => <div>TOTP Settings</div>,
}));

vi.mock("@/features/settings/components/data-retention-settings", () => ({
  DataRetentionSettings: (props: unknown) => {
    dataRetentionSettingsMock(props);
    return <div>Data Retention Settings</div>;
  },
}));

vi.mock("@/features/settings/components/conversation-archive-settings", () => ({
  ConversationArchiveSettings: () => <div>Conversation Archive Settings</div>,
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
      permissions: ADMIN_PERMISSIONS,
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

  it("renders the security-bearing controls read-only for an operator (write without security:write)", async () => {
    useAuthStore.setState({ permissions: OPERATOR_PERMISSIONS });
    useUpstreamProxyAdminMock.mockReturnValue({
      upstreamProxyQuery: { data: createUpstreamProxyAdmin(), error: null },
      createEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      createPoolMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      addPoolMemberMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      testEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
    });
    renderSettings();

    expect(screen.queryByText("Read-only access")).not.toBeInTheDocument();
    await openSection("API keys");
    expect(apiKeysSectionMock).toHaveBeenCalledWith(
      expect.objectContaining({ disabled: false, policyControlsDisabled: true }),
    );

    await openSection("Network");
    expect(firewallSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(upstreamProxySettingsMock).toHaveBeenCalledWith(
      expect.objectContaining({ busy: false, canCreateEndpoint: false }),
    );
    await openSection("Models");
    expect(modelSourcesSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: false }));
  });

  it.each([
    ["Routing", ["Routing Settings"]],
    [
      "Reliability",
      ["Resilience Settings", "Session Bridge Settings", "Background Jobs Settings", "Upstream Timeout Settings"],
    ],
    ["Network", ["Firewall Section", "Upstream Proxy Settings"]],
    ["Models", ["Model Sources Settings", "Model Catalogue Settings"]],
    ["Quota planner", ["Quota Planner Section"]],
    ["Sessions", ["Sticky Sessions Section"]],
    ["Data", ["Data Retention Settings", "Conversation Archive Settings"]],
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

  it("falls back to General for an unknown or forbidden section", () => {
    const unknown = renderSettings("/settings?section=nope");
    expect(screen.getByText("Appearance Settings")).toBeVisible();
    unknown.unmount();

    useAuthStore.setState({ canWrite: false, permissions: [], passwordManagementEnabled: false, user: null });
    renderSettings("/settings?section=api-keys");
    expect(screen.getByText("Appearance Settings")).toBeVisible();
    expect(screen.queryByRole("link", { name: "API keys" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Access" })).not.toBeInTheDocument();
    expect(apiKeysSectionMock).not.toHaveBeenCalled();
  });

  it("drops a visited section when the session loses the permission for it", async () => {
    renderSettings();
    await openSection("API keys");
    await openSection("Network");
    expect(screen.getByText("Upstream Proxy Settings")).toBeVisible();

    act(() => useAuthStore.setState({ canWrite: false, permissions: VIEWER_PERMISSIONS }));

    expect(screen.queryByText("API Keys Section")).not.toBeInTheDocument();
    expect(screen.queryByText("Upstream Proxy Settings")).not.toBeInTheDocument();
    expect(screen.getByText("Firewall Section")).toBeVisible();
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

  it("disables write-capable sections and hides restricted surfaces for read-only guests", async () => {
    useAuthStore.setState({ canWrite: false });
    // The guest query is disabled, so it usually has no data; the cached-data
    // case is covered separately below.
    useUpstreamProxyAdminMock.mockReturnValue({
      upstreamProxyQuery: { data: undefined, error: null },
      createEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      createPoolMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      addPoolMemberMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      testEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
    });

    renderSettings();

    expect(screen.getByText("You are viewing the dashboard with read-only guest access. Admin controls are disabled.")).toBeInTheDocument();
    expect(screen.queryByText("Guest Access Settings")).not.toBeInTheDocument();
    expect(screen.queryByText("Password Settings")).not.toBeInTheDocument();
    expect(screen.queryByText("Session Settings")).not.toBeInTheDocument();
    expect(importSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(telemetrySettingsMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    // Backend answers API-key and upstream-proxy reads with 403 for guests, so
    // the section is not mounted and the admin query is never enabled.
    expect(screen.queryByText("API Keys Section")).not.toBeInTheDocument();
    expect(apiKeysSectionMock).not.toHaveBeenCalled();
    expect(useUpstreamProxyAdminMock).toHaveBeenCalledWith({ enabled: false });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    for (const name of ["Routing", "Reliability", "Network", "Models", "Quota planner", "Data"]) {
      await openSection(name);
    }

    expect(routingSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(firewallSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(quotaPlannerSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: true }));
    expect(dataRetentionSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(upstreamTimeoutSettingsMock).toHaveBeenCalledWith(expect.objectContaining({ busy: true }));
    expect(screen.queryByText("Upstream Proxy Settings")).not.toBeInTheDocument();
    expect(upstreamProxySettingsMock).not.toHaveBeenCalled();
    expect(screen.queryByText("Sticky Sessions Section")).not.toBeInTheDocument();
    expect(stickySessionsSectionMock).not.toHaveBeenCalled();
  });

  it("does not render cached upstream-proxy data for read-only guests", async () => {
    useAuthStore.setState({ canWrite: false });
    // `enabled: false` only stops fetching: data cached by an earlier admin
    // session is still returned by the hook and must not reach the card.
    useUpstreamProxyAdminMock.mockReturnValue({
      upstreamProxyQuery: { data: createUpstreamProxyAdmin(), error: null },
      createEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      createPoolMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      addPoolMemberMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
      testEndpointMutation: { isPending: false, error: null, mutateAsync: vi.fn() },
    });

    renderSettings();
    await openSection("Network");

    expect(screen.getByText("Firewall Section")).toBeInTheDocument();
    expect(screen.queryByText("Upstream Proxy Settings")).not.toBeInTheDocument();
    expect(upstreamProxySettingsMock).not.toHaveBeenCalled();
  });

  it("mounts API key and sticky-session sections and enables the upstream-proxy query for writers", async () => {
    renderSettings();
    expect(useUpstreamProxyAdminMock).toHaveBeenCalledWith({ enabled: true });

    await openSection("API keys");
    expect(screen.getByText("API Keys Section")).toBeInTheDocument();
    expect(apiKeysSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: false }));

    await openSection("Network");
    expect(screen.getByText("Upstream Proxy Settings")).toBeInTheDocument();
    await openSection("Sessions");
    expect(screen.getByText("Sticky Sessions Section")).toBeInTheDocument();
    expect(stickySessionsSectionMock).toHaveBeenCalledWith(expect.objectContaining({ disabled: false }));
  });

  it("mounts the Access card for a fully signed-in Viewer (own password and TOTP, no security controls)", async () => {
    useAuthStore.setState({
      canWrite: false,
      permissions: VIEWER_PERMISSIONS,
      passwordSessionActive: true,
      user: createSessionUser({ id: "user_viewer", username: "viewer" }),
    });

    renderSettings("/settings?section=access");

    expect(screen.getByRole("heading", { name: "Access" })).toBeInTheDocument();
    expect(await screen.findByText("Password Settings")).toBeInTheDocument();
    expect(await screen.findByText("TOTP Settings")).toBeInTheDocument();
    expect(screen.queryByText("Guest Access Settings")).not.toBeInTheDocument();
    expect(screen.queryByText("Session Settings")).not.toBeInTheDocument();
    expect(apiKeysSectionMock).not.toHaveBeenCalled();
  });

  it("folds guest access, password, session and TOTP into the Access card in today's order", async () => {
    useAuthStore.setState({ passwordSessionActive: true });
    renderSettings("/settings?section=access");

    const card = document.getElementById("access");
    expect(card).not.toBeNull();
    expect(screen.getByRole("heading", { name: "Access" })).toBeInTheDocument();
    await screen.findByText("TOTP Settings");
    const labels = ["Guest Access Settings", "Password Settings", "Session Settings", "TOTP Settings"].map(
      (label) => screen.getByText(label),
    );
    expect(labels.every((node) => card?.contains(node))).toBe(true);
    // Each control follows the previous one: today's order, nothing reshuffled.
    expect(
      labels.slice(1).every((node, index) => Boolean(labels[index].compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)),
    ).toBe(true);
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

  it("opens Network on the legacy firewall link", () => {
    renderSettings("/settings?advanced=1#firewall");

    expect(screen.getByText("Firewall Section")).toBeVisible();
    expect(screen.getByRole("link", { name: "Network" })).toHaveAttribute("aria-current", "page");
    expect(firewallSectionMock).toHaveBeenCalled();
  });

  it("waits for the model sources above it before scrolling to the model catalogue", async () => {
    // A late model-sources response would push the one-shot scroll target away.
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    let resolveSources: ((value: unknown) => void) | undefined;
    const sourcesQuery = queryClient.fetchQuery({
      queryKey: ["model-sources", "list"],
      queryFn: () =>
        new Promise((resolve) => {
          resolveSources = resolve;
        }),
    });
    const scrollIntoView = vi.fn();
    const elementLookup = vi
      .spyOn(document, "getElementById")
      .mockReturnValue({ scrollIntoView } as unknown as HTMLElement);
    const animationFrame = vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      callback(0);
      return 1;
    });

    const view = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/settings#model-catalogue"]}>
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(scrollIntoView).not.toHaveBeenCalled();

    await act(async () => {
      resolveSources?.({ sources: [] });
      await sourcesQuery;
    });

    await waitFor(() => expect(scrollIntoView).toHaveBeenCalledTimes(1));

    view.unmount();
    animationFrame.mockRestore();
    elementLookup.mockRestore();
  });


  it("mounts the Access card for a reverse-proxy account that cannot write", async () => {
    // No password session, no `write`: its own two-factor is still how it
    // confirms sensitive changes, so the card must be reachable.
    useAuthStore.setState({
      canWrite: false,
      passwordManagementEnabled: true,
      passwordSessionActive: false,
      user: createSessionUser({ id: "user_viewer", username: "viewer" }),
    });

    renderSettings("/settings?section=access");

    expect(await screen.findByRole("heading", { name: "Access" })).toBeInTheDocument();
  });
});
