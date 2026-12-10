import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import type { ModelSource } from "@/features/model-sources/schemas";
import { createModelSource } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";

import { ModelSourcesSettings } from "./model-sources-settings";

type SourceModel = ModelSource["models"][number];

function sourceWithModels(models: Array<Pick<SourceModel, "model" | "contextWindow" | "isEnabled">>): ModelSource {
  const [template] = createModelSource().models;
  return createModelSource({
    name: "ch-relay",
    models: models.map((model, index) => ({ ...template, ...model, id: index + 1, displayName: model.model })),
  });
}

function serveSources(source: ModelSource) {
  server.use(http.get("/api/model-sources/", () => HttpResponse.json({ sources: [source] })));
}

describe("ModelSourcesSettings context window warning", () => {
  it("names enabled models that fall back to the default window", async () => {
    serveSources(
      sourceWithModels([
        { model: "http/gpt-6-astra", contextWindow: null, isEnabled: true },
        { model: "http/gpt-6-sol", contextWindow: 272000, isEnabled: true },
      ]),
    );
    renderWithProviders(<ModelSourcesSettings />);

    expect(
      await screen.findByText(
        "No explicit context window set for http/gpt-6-astra. Matching registry models inherit their upstream window; unmatched models fall back to 128,000 tokens. Set a value in Edit only if you need to override or clamp it.",
      ),
    ).toBeInTheDocument();
  });

  it("shows no warning when every enabled model declares a window", async () => {
    serveSources(
      sourceWithModels([
        { model: "http/gpt-6-sol", contextWindow: 272000, isEnabled: true },
        { model: "http/old", contextWindow: null, isEnabled: false },
      ]),
    );
    renderWithProviders(<ModelSourcesSettings />);

    await userEvent.setup().click(await screen.findByRole("button", { name: "View ch-relay model source" }));
    expect(within(screen.getByRole("dialog", { name: "ch-relay" })).getByText("http/old")).toBeInTheDocument();
    expect(screen.queryByText(/No explicit context window set/)).not.toBeInTheDocument();
  });

  it("shows the warning, address and models to read-only sessions in the details dialog", async () => {
    const source = sourceWithModels([{ model: "http/gpt-6-astra", contextWindow: null, isEnabled: true }]);
    serveSources(source);
    renderWithProviders(<ModelSourcesSettings disabled />);

    await userEvent.setup().click(await screen.findByRole("button", { name: "View ch-relay model source" }));

    const dialog = within(screen.getByRole("dialog", { name: "ch-relay" }));
    expect(dialog.getByText(source.baseUrl)).toBeInTheDocument();
    expect(dialog.getByText("http/gpt-6-astra")).toBeInTheDocument();
    expect(dialog.getByText(/No explicit context window set for http\/gpt-6-astra/)).toBeInTheDocument();
  });
});
