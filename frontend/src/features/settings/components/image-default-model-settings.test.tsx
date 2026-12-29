import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";

import { ImageDefaultModelSettings } from "@/features/settings/components/image-default-model-settings";
import { isAdmittedImageModel } from "@/features/settings/image-models";
import { buildSettingsUpdateRequest } from "@/features/settings/payload";
import type { DashboardSettings } from "@/features/settings/schemas";
import { createDashboardSettings } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";

const INHERITED = {
  images_default_model: {
    source: "env" as const,
    envValue: "gpt-image-2.5-sunburst",
    default: "gpt-image-2",
  },
};
const OWNED = {
  images_default_model: {
    source: "dashboard" as const,
    envValue: "gpt-image-2",
    default: "gpt-image-2",
  },
};

function renderRow(settings: DashboardSettings, { busy = false, onSave = vi.fn().mockResolvedValue(undefined) } = {}) {
  renderWithProviders(<ImageDefaultModelSettings settings={settings} busy={busy} onSave={onSave} />);
  return onSave;
}

describe("ImageDefaultModelSettings", () => {
  it("shows the inherited value as a placeholder with its source", () => {
    renderRow(
      createDashboardSettings({
        imagesDefaultModel: "gpt-image-2.5-sunburst",
        provenance: INHERITED,
      }),
    );

    const input = screen.getByRole("combobox", { name: "Default image model" });
    expect(input).toHaveValue("");
    expect(input).toHaveAttribute("placeholder", "gpt-image-2.5-sunburst");
    expect(screen.getByText("Inherited from environment (gpt-image-2.5-sunburst)")).toBeInTheDocument();
  });

  it("saves a typed name and sends null for an empty field", async () => {
    const user = userEvent.setup();
    const settings = createDashboardSettings({
      imagesDefaultModel: "gpt-image-2",
      provenance: INHERITED,
    });
    const onSave = renderRow(settings);

    const input = screen.getByRole("combobox", { name: "Default image model" });
    await user.type(input, "gpt-image-2.6-flare");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenLastCalledWith(
      buildSettingsUpdateRequest(settings, {
        imagesDefaultModel: "gpt-image-2.6-flare",
      }),
    );

    await user.clear(input);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenLastCalledWith(buildSettingsUpdateRequest(settings, { imagesDefaultModel: null }));
  });

  it("shows a dashboard value and resets it to inherited", async () => {
    const user = userEvent.setup();
    const settings = createDashboardSettings({
      imagesDefaultModel: "gpt-image-2.6-flare",
      provenance: OWNED,
    });
    const onSave = renderRow(settings);

    expect(screen.getByRole("combobox", { name: "Default image model" })).toHaveValue("gpt-image-2.6-flare");
    await user.click(screen.getByRole("button", { name: "Reset to inherited" }));
    expect(onSave).toHaveBeenCalledWith(buildSettingsUpdateRequest(settings, { imagesDefaultModel: null }));
  });

  it("keeps the draft and raises no unhandled rejection when saving fails", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockRejectedValue(new Error("rejected"));
    renderRow(
      createDashboardSettings({
        imagesDefaultModel: "gpt-image-2.6-flare",
        provenance: OWNED,
      }),
      { onSave },
    );

    const input = screen.getByRole("combobox", { name: "Default image model" });
    await user.clear(input);
    await user.type(input, "gpt-image-3");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await user.click(screen.getByRole("button", { name: "Reset to inherited" }));

    expect(onSave).toHaveBeenCalledTimes(2);
    expect(input).toHaveValue("gpt-image-3");
  });

  it("keeps a typed draft when a conflict refetch brings another writer's value", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockRejectedValue(new Error("conflict"));
    const settings = createDashboardSettings({
      imagesDefaultModel: "gpt-image-2.6-flare",
      provenance: OWNED,
    });
    const { rerender } = renderWithProviders(
      <ImageDefaultModelSettings settings={settings} busy={false} onSave={onSave} />,
    );

    const input = screen.getByRole("combobox", { name: "Default image model" });
    await user.clear(input);
    await user.type(input, "gpt-image-latest");
    await user.click(screen.getByRole("button", { name: "Save" }));
    const refetched = {
      ...settings,
      imagesDefaultModel: "gpt-image-2.6-sunburst",
      version: (settings.version ?? 0) + 1,
    };
    rerender(<ImageDefaultModelSettings settings={refetched} busy={false} onSave={onSave} />);

    expect(input).toHaveValue("gpt-image-latest");
  });

  it("follows a refetched value while the field is clean, and the saved value after a save", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    const settings = createDashboardSettings({
      imagesDefaultModel: "gpt-image-2.6-flare",
      provenance: OWNED,
    });
    const { rerender } = renderWithProviders(
      <ImageDefaultModelSettings settings={settings} busy={false} onSave={onSave} />,
    );
    const input = screen.getByRole("combobox", { name: "Default image model" });

    rerender(
      <ImageDefaultModelSettings
        settings={{ ...settings, imagesDefaultModel: "gpt-image-2.6-sunburst" }}
        busy={false}
        onSave={onSave}
      />,
    );
    expect(input).toHaveValue("gpt-image-2.6-sunburst");

    await user.click(screen.getByRole("button", { name: "Reset to inherited" }));
    rerender(
      <ImageDefaultModelSettings
        settings={{ ...settings, imagesDefaultModel: "gpt-image-2", provenance: INHERITED }}
        busy={false}
        onSave={onSave}
      />,
    );
    expect(input).toHaveValue("");
  });

  it("shows another writer's newer value after a successful save, whichever arrives first", async () => {
    const user = userEvent.setup();
    const settings = createDashboardSettings({
      imagesDefaultModel: "gpt-image-2.6-flare",
      provenance: OWNED,
      version: 3,
    });
    const newer = { ...settings, imagesDefaultModel: "gpt-image-2.6-sunburst", version: 5 };
    let finish = () => {};
    const onSave = vi.fn(() => new Promise<void>((resolve) => (finish = resolve)));
    const { rerender } = renderWithProviders(
      <ImageDefaultModelSettings settings={settings} busy={false} onSave={onSave} />,
    );
    const input = screen.getByRole("combobox", { name: "Default image model" });

    // Refetch lands before the save settles.
    await user.clear(input);
    await user.type(input, "gpt-image-3");
    await user.click(screen.getByRole("button", { name: "Save" }));
    rerender(<ImageDefaultModelSettings settings={newer} busy={false} onSave={onSave} />);
    await act(async () => finish());
    expect(input).toHaveValue("gpt-image-2.6-sunburst");

    // Save settles before the refetch lands.
    await user.clear(input);
    await user.type(input, "gpt-image-latest");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await act(async () => finish());
    rerender(
      <ImageDefaultModelSettings
        settings={{ ...newer, imagesDefaultModel: "gpt-image-2", version: 7 }}
        busy={false}
        onSave={onSave}
      />,
    );
    expect(input).toHaveValue("gpt-image-2");
  });

  it("disables the controls while busy or read-only", () => {
    renderRow(
      createDashboardSettings({
        imagesDefaultModel: "gpt-image-2",
        provenance: OWNED,
      }),
      { busy: true },
    );

    expect(screen.getByRole("combobox", { name: "Default image model" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reset to inherited" })).toBeDisabled();
  });

  it("is hidden when the backend predates the setting", () => {
    const settings = createDashboardSettings();
    delete (settings as { imagesDefaultModel?: string }).imagesDefaultModel;
    renderRow(settings);

    expect(screen.queryByRole("combobox", { name: "Default image model" })).not.toBeInTheDocument();
  });

  it("suggests only names the server admits, including catalog collisions", async () => {
    const tooLong = `gpt-image-${"a".repeat(55)}`;
    server.use(
      http.get("/api/models", () =>
        HttpResponse.json({
          models: [
            { id: "gpt-5.1", name: "GPT 5.1" },
            { id: "gpt-image-2.6-sunburst", name: "Catalog image model" },
            { id: "gpt-image-2", name: "gpt-image-2", imageOnly: true },
            { id: "gpt-image-2.6_flare", name: "underscore", sourceOnly: true },
            { id: tooLong, name: "too long", sourceOnly: true },
          ],
        }),
      ),
    );
    renderRow(
      createDashboardSettings({
        imagesDefaultModel: "gpt-image-2",
        provenance: INHERITED,
      }),
    );

    const suggested = () =>
      Array.from(document.querySelectorAll("#image-default-model-suggestions option"), (o) => o.getAttribute("value"));
    await waitFor(() => expect(suggested()).toHaveLength(2));
    expect(new Set(suggested())).toEqual(new Set(["gpt-image-2.6-sunburst", "gpt-image-2"]));
  });
});

describe("isAdmittedImageModel", () => {
  it("matches the backend admission rule", () => {
    for (const id of ["gpt-image-2", "gpt-image-2.6-flare", "gpt-image-latest", `gpt-image-${"a".repeat(54)}`]) {
      expect(isAdmittedImageModel(id)).toBe(true);
    }
    for (const id of ["dall-e-3", "gpt-image-", "gpt-image-2.6_flare", "GPT-IMAGE-2", `gpt-image-${"a".repeat(55)}`]) {
      expect(isAdmittedImageModel(id)).toBe(false);
    }
  });
});
