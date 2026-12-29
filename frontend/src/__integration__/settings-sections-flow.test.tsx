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

  it("saves the default image model through the real settings PUT", async () => {
    const puts: Record<string, unknown>[] = [];
    server.use(
      http.get("/api/settings", () =>
        HttpResponse.json(
          createDashboardSettings({
            imagesDefaultModel: "gpt-image-2",
            version: 1,
          }),
        ),
      ),
      http.put("/api/settings", async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        puts.push(body);
        if (body.imagesDefaultModel === "dall-e-3") {
          return HttpResponse.json(
            {
              error: {
                code: "invalid_images_default_model",
                message:
                  "imagesDefaultModel must be gpt-image- followed by lowercase letters or digits joined by single '.' or '-', at most 64 characters",
              },
            },
            { status: 400 },
          );
        }
        return HttpResponse.json(
          createDashboardSettings({
            imagesDefaultModel: String(body.imagesDefaultModel),
            provenance: {
              images_default_model: {
                source: "dashboard",
                envValue: "gpt-image-2",
                default: "gpt-image-2",
              },
            },
            version: 2,
          }),
        );
      }),
    );
    const user = userEvent.setup({ delay: null });
    window.history.pushState({}, "", "/settings?section=models");
    renderWithProviders(<App />);

    const input = await screen.findByRole("combobox", {
      name: "Default image model",
    });
    await user.type(input, "dall-e-3");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(
      await screen.findByText(
        "imagesDefaultModel must be gpt-image- followed by lowercase letters or digits joined by single '.' or '-', at most 64 characters",
      ),
    ).toBeInTheDocument();
    expect(input).toHaveValue("dall-e-3");

    await user.clear(input);
    await user.type(input, "gpt-image-2.6-flare");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts[1]).toMatchObject({
      imagesDefaultModel: "gpt-image-2.6-flare",
      expectedVersion: 1,
    });
    expect(await screen.findByText("Settings saved")).toBeInTheDocument();
  });

  it("reports a save that reached a backend without the setting as failed", async () => {
    let reads = 0;
    const puts: Record<string, unknown>[] = [];
    const owned = createDashboardSettings({
      imagesDefaultModel: "gpt-image-2",
      provenance: {
        images_default_model: {
          source: "dashboard",
          envValue: "gpt-image-2",
          default: "gpt-image-2",
        },
      },
    });
    const oldBackend = createDashboardSettings();
    delete (oldBackend as { imagesDefaultModel?: string }).imagesDefaultModel;
    server.use(
      http.get("/api/settings", () => {
        reads += 1;
        return HttpResponse.json(owned);
      }),
      // HA rollout: the PUT lands on a replica that ignores the new field.
      http.put("/api/settings", async ({ request }) => {
        puts.push((await request.json()) as Record<string, unknown>);
        return HttpResponse.json(oldBackend);
      }),
    );
    const user = userEvent.setup({ delay: null });
    window.history.pushState({}, "", "/settings?section=models");
    renderWithProviders(<App />);
    const input = await screen.findByRole("combobox", {
      name: "Default image model",
    });

    // Toasts from earlier actions or tests may still be mounted: compare counts per action.
    const notSupported =
      "This server does not support the default image model setting yet. Retry once the update has rolled out.";
    // Count toasts only: the settings page also renders the mutation error inline.
    const toasts = (text: string) =>
      Array.from(document.querySelectorAll("[data-sonner-toast]")).filter((node) => node.textContent?.includes(text))
        .length;
    const expectReportedFailure = async (act: () => Promise<void>, sent: string | null) => {
      const before = {
        reads,
        puts: puts.length,
        errors: toasts(notSupported),
        saved: toasts("Settings saved"),
      };
      await act();
      await waitFor(() => expect(puts).toHaveLength(before.puts + 1));
      expect(puts.at(-1)).toMatchObject({ imagesDefaultModel: sent });
      await waitFor(() => expect(toasts(notSupported)).toBeGreaterThan(before.errors));
      await waitFor(() => expect(reads).toBeGreaterThan(before.reads));
      expect(toasts("Settings saved")).toBe(before.saved);
    };

    await expectReportedFailure(async () => {
      await user.clear(input);
      await user.type(input, "gpt-image-3");
      await user.click(screen.getByRole("button", { name: "Save" }));
    }, "gpt-image-3");
    expect(input).toHaveValue("gpt-image-3");
    await expectReportedFailure(() => user.click(screen.getByRole("button", { name: "Reset to inherited" })), null);
  });

  it("keeps a successful save when the settings refetch fails", async () => {
    let reads = 0;
    const puts: Record<string, unknown>[] = [];
    const owned = {
      images_default_model: { source: "dashboard" as const, envValue: "gpt-image-2", default: "gpt-image-2" },
    };
    let stored = createDashboardSettings({ imagesDefaultModel: "gpt-image-2.6-flare", provenance: owned, version: 1 });
    server.use(
      // Only the first read succeeds; every refetch after a save fails.
      http.get("/api/settings", () => {
        reads += 1;
        return reads === 1 ? HttpResponse.json(stored) : new HttpResponse(null, { status: 503 });
      }),
      http.put("/api/settings", async ({ request }) => {
        const body = (await request.json()) as Record<string, unknown>;
        puts.push(body);
        const model = body.imagesDefaultModel as string | null;
        stored = createDashboardSettings({
          imagesDefaultModel: model ?? "gpt-image-2",
          provenance: model === null ? { images_default_model: { ...owned.images_default_model, source: "default" as const } } : owned,
          version: (stored.version ?? 0) + 1,
        });
        return HttpResponse.json(stored);
      }),
    );
    const user = userEvent.setup({ delay: null });
    window.history.pushState({}, "", "/settings?section=models");
    renderWithProviders(<App />);
    const input = await screen.findByRole("combobox", { name: "Default image model" });

    await user.clear(input);
    await user.type(input, "gpt-image-latest");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(reads).toBeGreaterThan(1));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeEnabled());
    expect(input).toHaveValue("gpt-image-latest");

    await user.click(screen.getByRole("button", { name: "Reset to inherited" }));
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts[1]).toMatchObject({ imagesDefaultModel: null, expectedVersion: 2 });
    await waitFor(() => expect(input).toHaveValue(""));
    expect(await screen.findByText("Default (gpt-image-2)")).toBeInTheDocument();
  });
});
