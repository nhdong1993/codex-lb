import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import App from "@/App";
import { createModelSource } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";

describe("settings sections flow integration", () => {
  it("keeps a typed timeout while another section saves a setting", async () => {
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const saved = vi.fn();
    server.events.on("response:mocked", ({ request, response }) => {
      if (request.method === "PUT" && new URL(request.url).pathname === "/api/settings") saved(response.status);
    });
    const user = userEvent.setup({ delay: null });
    window.history.pushState({}, "", "/settings?section=reliability");
    renderWithProviders(<App />);

    await user.type(await screen.findByRole("spinbutton", { name: "Upstream connect timeout" }), "12");
    await user.click(screen.getByRole("link", { name: "General" }));
    await user.click(await screen.findByRole("switch", { name: "Allow import without overwrite" }));
    await waitFor(() => expect(saved).toHaveBeenCalledWith(200));
    await user.click(screen.getByRole("link", { name: "Reliability" }));

    expect(screen.getByRole("spinbutton", { name: "Upstream connect timeout" })).toHaveValue(12);
    server.events.removeAllListeners();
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
});
