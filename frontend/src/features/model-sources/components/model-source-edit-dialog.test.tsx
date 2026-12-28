import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { describe, expect, it, vi } from "vitest";

import { renderWithProviders } from "@/test/utils";
import type { ModelSource } from "@/features/model-sources/schemas";

import { ModelSourceEditDialog } from "./model-source-edit-dialog";

vi.mock("sonner", () => ({ toast: { error: vi.fn(), success: vi.fn() } }));

function createModelSource(overrides: Partial<ModelSource> = {}): ModelSource {
  return {
    id: "src_1",
    name: "vllm-local",
    kind: "openai_compatible",
    baseUrl: "http://127.0.0.1:8000/v1",
    isEnabled: true,
    healthStatus: "unknown",
    supportsChatCompletions: true,
    supportsResponses: false,
    supportsAudioTranscriptions: false,
    supportsEmbeddings: false,
    timeoutSeconds: null,
    maxConcurrency: null,
    createdAt: "2026-07-03T00:00:00Z",
    updatedAt: "2026-07-03T00:00:00Z",
    models: [
      {
        id: 1,
        sourceId: "src_1",
        model: "Qwen/Qwen3.6-27B-FP8",
        displayName: "Qwen/Qwen3.6-27B-FP8",
        contextWindow: 32768,
        maxOutputTokens: 4096,
        supportsStreaming: true,
        supportsTools: true,
        supportsVision: false,
        inputPer1M: 0.5,
        cachedInputPer1M: null,
        outputPer1M: 1.5,
        audioPerMinute: null,
        rawMetadataJson: null,
        isEnabled: true,
        createdAt: "2026-07-03T00:00:00Z",
        updatedAt: "2026-07-03T00:00:00Z",
      },
    ],
    ...overrides,
  };
}

describe("ModelSourceEditDialog", () => {
  it("prefills existing fields including pricing and models", () => {
    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={createModelSource()}
        onOpenChange={vi.fn()}
        onSubmit={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(screen.getByLabelText("Name")).toHaveValue("vllm-local");
    expect(screen.getByLabelText("Base URL")).toHaveValue("http://127.0.0.1:8000/v1");
    expect(screen.getByDisplayValue("Qwen/Qwen3.6-27B-FP8")).toBeInTheDocument();
    expect(screen.getByDisplayValue("0.5")).toBeInTheDocument();
    expect(screen.getByDisplayValue("1.5")).toBeInTheDocument();
  });

  it("submits edited pricing and omits blank api key", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={createModelSource()}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const outputPrice = screen.getByDisplayValue("1.5");
    await user.clear(outputPrice);
    await user.type(outputPrice, "2.25");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const [sourceId, payload] = onSubmit.mock.calls[0];
    expect(sourceId).toBe("src_1");
    expect("apiKey" in payload).toBe(false);
    expect(payload.models).toHaveLength(1);
    expect(payload.models[0]).toMatchObject({
      model: "Qwen/Qwen3.6-27B-FP8",
      inputPer1M: 0.5,
      outputPer1M: 2.25,
    });
    expect(payload.supportsAudioTranscriptions).toBe(false);
    expect(payload.supportsEmbeddings).toBe(false);
  });

  it("carries an enabled embeddings capability through submit", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={createModelSource({ supportsEmbeddings: true })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const [, payload] = onSubmit.mock.calls[0];
    expect(payload.supportsEmbeddings).toBe(true);
  });

  it("preserves disabled model rows during edits", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const source = createModelSource({
      models: [
        {
          ...createModelSource().models[0],
          model: "enabled-model",
          displayName: "enabled-model",
          isEnabled: true,
          contextWindow: 2048,
          supportsVision: true,
        },
        {
          ...createModelSource().models[0],
          id: 2,
          model: "disabled-model",
          displayName: "disabled-model",
          isEnabled: false,
          contextWindow: 4096,
          supportsVision: false,
        },
      ],
    });

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={source}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const outputPrice = screen.getByDisplayValue("1.5");
    await user.clear(outputPrice);
    await user.type(outputPrice, "2.0");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][1].models).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          model: "enabled-model",
          isEnabled: true,
          contextWindow: 2048,
          outputPer1M: 2,
          supportsVision: true,
        }),
        expect.objectContaining({
          model: "disabled-model",
          isEnabled: false,
          contextWindow: 4096,
          outputPer1M: 2,
          supportsVision: false,
        }),
      ]),
    );
  });

  it("omits model rows when only source-level fields changed", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const source = createModelSource({
      models: [
        {
          ...createModelSource().models[0],
          model: "m-one",
          displayName: "m-one",
          contextWindow: 2048,
          outputPer1M: 1.0,
        },
        {
          ...createModelSource().models[0],
          id: 2,
          model: "m-two",
          displayName: "m-two",
          contextWindow: 4096,
          outputPer1M: 2.0,
        },
      ],
    });

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={source}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.clear(screen.getByLabelText("Name"));
    await user.type(screen.getByLabelText("Name"), "vllm-local-updated");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][1];
    expect(payload.name).toBe("vllm-local-updated");
    expect(payload.models).toBeUndefined();
  });

  it("prefills and submits the audio per-minute rate", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const source = createModelSource();
    source.models[0].audioPerMinute = 0.3;

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={source}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const audioPrice = screen.getByDisplayValue("0.3");
    await user.clear(audioPrice);
    await user.type(audioPrice, "0.45");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][1].models[0].audioPerMinute).toBe(0.45);
  });

  it("toggles reasoning support via raw metadata while keeping other keys", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const source = createModelSource();
    source.models[0].rawMetadataJson = '{"custom_key": "kept"}';

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={source}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    expect(screen.getByRole("checkbox", { name: "Reasoning: Qwen/Qwen3.6-27B-FP8" })).not.toBeChecked();
    await user.click(screen.getByRole("checkbox", { name: "Reasoning: Qwen/Qwen3.6-27B-FP8" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const rawMetadata = JSON.parse(onSubmit.mock.calls[0][1].models[0].rawMetadataJson);
    expect(rawMetadata).toEqual({
      custom_key: "kept",
      supports_reasoning: true,
      supported_reasoning_levels: ["low", "medium", "high"],
      default_reasoning_level: "medium",
    });
  });

  it("prefills the reasoning toggle from raw metadata", () => {
    const source = createModelSource();
    source.models[0].rawMetadataJson = JSON.stringify({
      supports_reasoning: true,
      supported_reasoning_levels: [
        { effort: "none", description: "disable chain of thought" },
        "provider-specific",
        "ultra",
      ],
      default_reasoning_level: "provider-specific",
    });

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={source}
        onOpenChange={vi.fn()}
        onSubmit={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    expect(screen.getByRole("checkbox", { name: "Reasoning: Qwen/Qwen3.6-27B-FP8" })).toBeChecked();
    expect(screen.getByLabelText("Supported reasoning efforts: Qwen/Qwen3.6-27B-FP8")).toHaveValue(
      "none, provider-specific, ultra",
    );
    expect(screen.getByRole("combobox", { name: "Default reasoning effort: Qwen/Qwen3.6-27B-FP8" })).toHaveTextContent(
      "provider-specific",
    );
  });

  it("keeps arbitrary reasoning efforts and renormalizes a stale default", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const source = createModelSource();
    source.models[0].rawMetadataJson = JSON.stringify({
      supports_reasoning: true,
      supported_reasoning_levels: ["none", "provider-specific", "ultra"],
      default_reasoning_level: "provider-specific",
    });

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={source}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const reasoningEfforts = screen.getByLabelText("Supported reasoning efforts: Qwen/Qwen3.6-27B-FP8");
    await user.clear(reasoningEfforts);
    await user.type(reasoningEfforts, "none, custom-tier");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const rawMetadata = JSON.parse(onSubmit.mock.calls[0][1].models[0].rawMetadataJson);
    expect(rawMetadata).toEqual({
      supports_reasoning: true,
      supported_reasoning_levels: ["none", "custom-tier"],
      default_reasoning_level: "none",
    });
  });

  function createTwoModelSource(): ModelSource {
    const [model] = createModelSource().models;
    return createModelSource({
      models: [
        {
          ...model,
          model: "m-one",
          displayName: "m-one",
          rawMetadataJson:
            '{"supports_reasoning": true, "supported_reasoning_levels": [{"effort": "low", "description": "Quick"}, "HIGH"], "default_reasoning_level": "high"}',
        },
        {
          ...model,
          id: 2,
          model: "m-two",
          displayName: null,
          contextWindow: 4096,
          supportsTools: false,
          inputPer1M: null,
          outputPer1M: 9,
          isEnabled: false,
          rawMetadataJson:
            '{ "supported_reasoning_levels": ["none", "max"], "default_reasoning_level": "max", "supports_reasoning": true }',
        },
      ],
    });
  }

  function renderEditDialog(source: ModelSource) {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ModelSourceEditDialog open busy={false} source={source} onOpenChange={vi.fn()} onSubmit={onSubmit} />,
    );
    return { onSubmit, user: userEvent.setup() };
  }

  it("prefills each model's own reasoning efforts and default", () => {
    renderEditDialog(createTwoModelSource());

    expect(screen.getByLabelText("Supported reasoning efforts: m-one")).toHaveValue("low, HIGH");
    // The catalog matches the default case-insensitively, so "high" is "HIGH" here.
    expect(screen.getByRole("combobox", { name: "Default reasoning effort: m-one" })).toHaveTextContent("HIGH");
    expect(screen.getByLabelText("Supported reasoning efforts: m-two")).toHaveValue("none, max");
    expect(screen.getByRole("combobox", { name: "Default reasoning effort: m-two" })).toHaveTextContent("max");
  });

  it("changes only the edited model and keeps retained level descriptions", async () => {
    const source = createTwoModelSource();
    const { onSubmit, user } = renderEditDialog(source);

    await user.type(screen.getByLabelText("Supported reasoning efforts: m-one"), ", ultra");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const [edited, untouched] = onSubmit.mock.calls[0][1].models;
    expect(JSON.parse(edited.rawMetadataJson)).toEqual({
      supports_reasoning: true,
      supported_reasoning_levels: [{ effort: "low", description: "Quick" }, "HIGH", "ultra"],
      default_reasoning_level: "HIGH",
    });
    expect(source.models[1]).toMatchObject(untouched);
  });

  it("turns reasoning off for one model only", async () => {
    const source = createTwoModelSource();
    const { onSubmit, user } = renderEditDialog(source);

    await user.click(screen.getByRole("checkbox", { name: "Reasoning: m-one" }));
    expect(screen.queryByLabelText("Supported reasoning efforts: m-one")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const { models } = onSubmit.mock.calls[0][1];
    expect(models[0].rawMetadataJson).toBeNull();
    expect(models[1].rawMetadataJson).toBe(source.models[1].rawMetadataJson);
  });

  it("sends no model rows when a reasoning edit is reverted", async () => {
    const { onSubmit, user } = renderEditDialog(createModelSource());
    const reasoning = screen.getByRole("checkbox", { name: "Reasoning: Qwen/Qwen3.6-27B-FP8" });

    await user.click(reasoning);
    await user.click(reasoning);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    expect(onSubmit.mock.calls[0][1].models).toBeUndefined();
  });

  it("shows an empty effort list when reasoning is on without declared levels", () => {
    const source = createModelSource();
    source.models[0].rawMetadataJson = '{"supports_reasoning": true}';
    renderEditDialog(source);

    expect(screen.getByLabelText("Supported reasoning efforts: Qwen/Qwen3.6-27B-FP8")).toHaveValue("");
  });

  it("keeps reasoning edits made on another page of models", async () => {
    const [model] = createModelSource().models;
    const { onSubmit, user } = renderEditDialog(
      createModelSource({
        models: Array.from({ length: 26 }, (_, index) => ({
          ...model,
          id: index + 1,
          model: `m-${index + 1}`,
          displayName: `m-${index + 1}`,
        })),
      }),
    );

    await user.click(screen.getByRole("checkbox", { name: "Reasoning: m-1" }));
    await user.click(screen.getByRole("button", { name: "Next page" }));
    await user.click(screen.getByRole("checkbox", { name: "Reasoning: m-26" }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const { models } = onSubmit.mock.calls[0][1];
    expect(models).toHaveLength(26);
    expect(
      models.filter((row: { rawMetadataJson: string | null }) => row.rawMetadataJson !== null)
        .map((row: { model: string }) => row.model),
    ).toEqual(["m-1", "m-26"]);
  });

  it("sends the api key only when the field is filled", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ModelSourceEditDialog
        open
        busy={false}
        source={createModelSource()}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.type(screen.getByLabelText("Upstream API key"), "sk-new-token");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][1].apiKey).toBe("sk-new-token");
  });
});

describe("ModelSourceEditDialog context window per model", () => {
  function sourceWithContexts(contexts: Record<string, number | null>): ModelSource {
    const [model] = createModelSource().models;
    return createModelSource({
      models: Object.entries(contexts).map(([id, contextWindow], index) => ({
        ...model,
        id: index + 1,
        model: id,
        displayName: index === 1 ? null : id,
        contextWindow,
        isEnabled: index !== 1,
      })),
    });
  }

  function renderEditDialog(source: ModelSource) {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ModelSourceEditDialog open busy={false} source={source} onOpenChange={vi.fn()} onSubmit={onSubmit} />,
    );
    return { onSubmit, user: userEvent.setup() };
  }

  const context = (model: string) => screen.getByLabelText(`Context Window: ${model}`);

  it("prefills each model's own context window", () => {
    renderEditDialog(sourceWithContexts({ a: 32768, b: 4096, c: null }));

    expect(context("a")).toHaveValue("32768");
    expect(context("b")).toHaveValue("4096");
    expect(context("c")).toHaveValue("");
  });

  it("changes only the edited model's context window", async () => {
    const source = sourceWithContexts({ a: 32768, b: 4096 });
    const { onSubmit, user } = renderEditDialog(source);

    await user.clear(context("a"));
    await user.type(context("a"), "65536");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const { models } = onSubmit.mock.calls[0][1];
    expect(models).toHaveLength(2);
    expect(models[0]).toMatchObject({ model: "a", contextWindow: 65536 });
    const responseOnly = ["id", "sourceId", "createdAt", "updatedAt"];
    const stored = Object.fromEntries(Object.entries(source.models[1]).filter(([key]) => !responseOnly.includes(key)));
    expect(models[1]).toStrictEqual(stored);
  });

  it("stores null for a cleared context window", async () => {
    const { onSubmit, user } = renderEditDialog(sourceWithContexts({ a: 32768, b: 4096 }));

    await user.clear(context("b"));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const contexts = onSubmit.mock.calls[0][1].models.map((row: { contextWindow: number | null }) => row.contextWindow);
    expect(contexts).toEqual([32768, null]);
  });

  it("sends no model rows when a context edit is reverted", async () => {
    const { onSubmit, user } = renderEditDialog(sourceWithContexts({ a: 32768 }));

    await user.clear(context("a"));
    await user.type(context("a"), "32768");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    expect(onSubmit.mock.calls[0][1].models).toBeUndefined();
  });

  it("maps context windows by model ID when the model list is reordered", async () => {
    const { onSubmit, user } = renderEditDialog(sourceWithContexts({ a: 32768, b: 4096, d: 2048 }));

    await user.clear(context("b"));
    await user.type(context("b"), "8192");
    await user.clear(screen.getByLabelText("Models"));
    await user.type(screen.getByLabelText("Models"), "b, c, a");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const rows = onSubmit.mock.calls[0][1].models.map(
      ({ model, contextWindow }: { model: string; contextWindow: number | null }) => [model, contextWindow],
    );
    expect(rows).toEqual([["b", 8192], ["c", null], ["a", 32768]]);
  });

  it("blocks saving an invalid context window typed on another page", async () => {
    const [model] = createModelSource().models;
    const { onSubmit, user } = renderEditDialog(
      createModelSource({
        models: Array.from({ length: 26 }, (_, index) => ({
          ...model,
          id: index + 1,
          model: `m-${index + 1}`,
          displayName: `m-${index + 1}`,
        })),
      }),
    );

    await user.click(screen.getByRole("button", { name: "Next page" }));
    await user.clear(context("m-26"));
    await user.type(context("m-26"), "32,768");
    await user.click(screen.getByRole("button", { name: "Previous page" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Context window of m-26 must be a whole number from 1 to 2147483647."));
    expect(onSubmit).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Next page" }));
    await user.clear(context("m-26"));
    await user.type(context("m-26"), "2147483647");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][1].models[25]).toMatchObject({ model: "m-26", contextWindow: 2147483647 });
  });

  it("keeps an unchanged stored context above the database limit", async () => {
    const { onSubmit, user } = renderEditDialog(sourceWithContexts({ a: 2147483648, b: 4096 }));

    await user.clear(context("b"));
    await user.type(context("b"), "8192");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    expect(onSubmit.mock.calls[0][1].models[0]).toMatchObject({ model: "a", contextWindow: 2147483648 });
  });

  it("blocks a changed context above the database limit", async () => {
    vi.mocked(toast.error).mockClear();
    const { onSubmit, user } = renderEditDialog(sourceWithContexts({ a: 2147483647 }));

    await user.clear(context("a"));
    await user.type(context("a"), "2147483648");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Context window of a must be a whole number from 1 to 2147483647."));
    expect(onSubmit).not.toHaveBeenCalled();
  });
});
