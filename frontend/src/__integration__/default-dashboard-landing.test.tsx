import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import App from "@/App";
import { renderWithProviders } from "@/test/utils";

describe("default dashboard landing", () => {
  afterEach(() => {
    window.history.pushState({}, "", "/");
  });

  it("opens the Overview from the site root and keeps the workbench one tab away", async () => {
    const user = userEvent.setup({ delay: null });
    window.history.pushState({}, "", "/");

    renderWithProviders(<App />);

    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/dashboard/overview");

    const tabs = screen.getByRole("navigation", { name: "Dashboard views" });
    await user.click(within(tabs).getByRole("link", { name: "Dashboard" }));

    await waitFor(() => expect(window.location.pathname).toBe("/dashboard"));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
  });
});
