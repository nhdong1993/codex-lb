import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import App from "@/App";
import { useAuthStore } from "@/features/auth/hooks/use-auth";
import { SettingsPage } from "@/features/settings/components/settings-page";
import { createDashboardSettings, createModelSource } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";

describe("settings sections flow integration", () => {
  it("keeps a typed timeout while another section saves a setting", async () => {
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const user = userEvent.setup({ delay: null });
    window.history.pushState({}, "", "/settings?section=reliability");
    renderWithProviders(<App />);

    await user.type(await screen.findByRole("spinbutton", { name: "Upstream connect timeout" }), "12");
    await user.click(screen.getByRole("link", { name: "General" }));
    const importSwitch = await screen.findByRole("switch", { name: "Allow import without overwrite" });
    const before = importSwitch.getAttribute("aria-checked");
    await user.click(importSwitch);
    // The switch shows the saved settings, so the new version has reached the page.
    await waitFor(() => expect(importSwitch).not.toHaveAttribute("aria-checked", before));
    await waitFor(() => expect(importSwitch).toBeEnabled());
    await user.click(screen.getByRole("link", { name: "Reliability" }));

    expect(screen.getByRole("spinbutton", { name: "Upstream connect timeout" })).toHaveValue(12);
  });

  it("offers the model sources loaded by the page as overflow targets", async () => {
    server.use(
      http.get("/api/model-sources/", () =>
        HttpResponse.json({
          sources: [createModelSource({ id: "src_responses", name: "Responses source", supportsResponses: true })],
        }),
      ),
    );
    const user = userEvent.setup({ delay: null });
    window.history.pushState({}, "", "/settings?section=routing");
    renderWithProviders(<App />);

    await user.click(await screen.findByRole("tab", { name: "Capacity" }));
    const overflow = screen.getByRole("combobox", {
      name: "Overflow to model source when all subscription accounts are exhausted",
    });
    await waitFor(() => expect(overflow).toBeEnabled());
    await user.click(overflow);

    expect(await screen.findByRole("option", { name: /Responses source/ })).toBeInTheDocument();
  });

  it("keeps the settings already being fetched when a guest signs in", async () => {
    let reads = 0;
    server.use(
      http.get("/api/settings", () => {
        reads += 1;
        return reads === 1 ? HttpResponse.json(createDashboardSettings()) : new HttpResponse(null, { status: 503 });
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: false } } });
    client.setQueryData(["settings", "detail"], createDashboardSettings({ clientAppTags: null }), {
      updatedAt: Date.now() - 35_000,
    });
    useAuthStore.setState({ canWrite: true });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/settings"]}>
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByRole("button", { name: "Add app" })).toBeInTheDocument();
    expect(reads).toBe(1);
  });
});
