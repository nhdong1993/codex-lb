import type { TFunction } from "i18next";
import { describe, expect, it } from "vitest";
import type { ModelSource, ModelSourceModel } from "@/features/model-sources/schemas";
import {
  bulkModelRows,
  createModelSourceFormSchema,
  initialModelSourceDraft,
  mergeFastModeMetadata,
  mergeReasoningMetadata,
  mergeSubagentMetadata,
  mergeToolTypeMetadata,
  modelInputsFromForm,
  modelRowsFromSource,
  modelSourceDraftReducer,
  modelsMissingContextWindow,
  newModelRow,
  parseBulkModelEntries,
  parseContextWindowInput,
  parseReasoningEffortsInput,
  sourceToolTypeStates,
  unanimousExtraExperimentalTools,
} from "./model-source-form";

const t = ((key: string) => key) as unknown as TFunction;
const schema = createModelSourceFormSchema(t);

describe("model-source-form reasoning effort normalization", () => {
  it("trims whitespace and preserves casing for effort values", () => {
    expect(parseReasoningEffortsInput("  Ultra,   xhigh , low  ")).toEqual([
      "Ultra",
      "xhigh",
      "low",
    ]);
  });

  it("preserves casing for declared default reasoning effort", () => {
    const parsed = JSON.parse(
      mergeReasoningMetadata(null, {
        state: "on",
        effortsInput: "Ultra, provider-specific, xhigh",
        defaultEffort: "  Provider-Specific  ",
      })!,
    );

    expect(parsed.supported_reasoning_levels).toEqual(["Ultra", "provider-specific", "xhigh"]);
    expect(parsed.default_reasoning_level).toBe("provider-specific");
  });

  it("stores Off explicitly, clears Auto, and keeps unrelated keys", () => {
    const stored = JSON.stringify({
      supports_reasoning: true,
      supported_reasoning_levels: ["low", "high"],
      default_reasoning_level: "high",
      custom_key: "kept",
    });
    const leftover = { effortsInput: "low, high", defaultEffort: "high" };
    expect(JSON.parse(mergeReasoningMetadata(stored, { state: "off", ...leftover })!)).toEqual({
      custom_key: "kept",
      supports_reasoning: false,
    });
    expect(JSON.parse(mergeReasoningMetadata(stored, { state: "auto", ...leftover })!)).toEqual({ custom_key: "kept" });
    expect(mergeReasoningMetadata(null, { state: "auto", ...leftover })).toBeNull();
  });

  it("returns the stored string itself when the row still holds what is stored", () => {
    const stored = '{ "supports_reasoning": true, "supported_reasoning_levels": ["a,b", "c"] }';
    expect(mergeReasoningMetadata(stored, { state: "on", effortsInput: "a,b, c", defaultEffort: "" })).toBe(stored);
  });
});

describe("model-source rows", () => {
  const values = { name: "source", baseUrl: "https://example.test/v1", apiKey: "" };

  it("creates mixed aliases and identity models with reasoning and tool declarations", () => {
    const parsed = schema.parse({
      ...values,
      models: [newModelRow(" cd/gpt-6-astra ", " cd/linxaq ", { state: "on", effortsInput: "high", defaultEffort: "high" }), { ...newModelRow("plain"), isEnabled: false }],
    });
    const models = modelInputsFromForm(parsed, {
      ...initialModelSourceDraft,
      toolTypes: { namespace: true, custom: false, web_search: true },
    });
    expect(models.map((model) => [model.model, model.isEnabled])).toEqual([
      ["cd/gpt-6-astra", true],
      ["plain", false],
    ]);
    expect(JSON.parse(models[0].rawMetadataJson!)).toMatchObject({
      upstream_model: "cd/linxaq",
      supports_reasoning: true,
      enabled_tool_types: ["namespace", "web_search"],
    });
    expect(JSON.parse(models[1].rawMetadataJson!)).toEqual({ enabled_tool_types: ["namespace", "web_search"] });
  });

  it.each([
    [[newModelRow("")], "modelSources.validation.modelIdRequired"],
    [[newModelRow("a"), newModelRow(" a ")], "modelSources.validation.modelIdDuplicate"],
    [[newModelRow("x".repeat(256))], "modelSources.validation.modelIdTooLong"],
    [[newModelRow("a", "y".repeat(256))], "modelSources.validation.modelIdTooLong"],
    [[], "modelSources.validation.modelsRequired"],
  ])("rejects invalid rows %#", (models, message) => {
    const result = schema.safeParse({ ...values, models });
    expect(result.success).toBe(false);
    expect(result.error?.issues.map((issue) => issue.message)).toContain(message);
  });
});

describe("model-source bulk paste", () => {
  it("parses comma and newline separated aliases", () => {
    expect(parseBulkModelEntries("http/a = a,\nplain\n")).toEqual([
      { model: "http/a", upstreamModel: "a" },
      { model: "plain" },
    ]);
  });

  it.each(["=target", "alias=", "alias=a=b", "alias=a, alias=b", " , ", `alias=${"x".repeat(256)}`])(
    "rejects malformed or duplicate entries: %s",
    (text) => {
      expect(parseBulkModelEntries(text)).toBeNull();
    },
  );

  it("skips public IDs that are already listed", () => {
    const entries = parseBulkModelEntries("http/a=a, http/b=b")!;
    expect(bulkModelRows([newModelRow("http/a", "a")], entries)).toEqual([newModelRow("http/b", "b")]);
  });
});

describe("model-source tool type metadata", () => {
  const raw = (metadata: Record<string, unknown> | null) => ({
    rawMetadataJson: metadata === null ? null : JSON.stringify(metadata),
  });

  it("reports a type only when every model forwards it", () => {
    const states = sourceToolTypeStates([
      raw({ experimental_supported_tools: ["namespace", "web_search"], apply_patch_tool_type: "freeform" }),
      raw({ experimental_supported_tools: ["namespace"] }),
    ]);
    expect(states.enabled).toEqual({ namespace: true, custom: false, web_search: false });
    expect(states.locked).toEqual({ namespace: false, custom: false, web_search: false });
  });

  it("locks types granted by advanced metadata on every model", () => {
    const states = sourceToolTypeStates([
      raw({ multi_agent_version: "v2", tool_mode: "code_mode_only", supports_search_tool: true }),
      raw({ multi_agent_version: "v2", tool_mode: "code_mode_only" }),
    ]);
    expect(states.enabled).toEqual({ namespace: true, custom: true, web_search: false });
    expect(states.locked).toEqual({ namespace: true, custom: true, web_search: false });
    expect(sourceToolTypeStates([]).enabled).toEqual({ namespace: false, custom: false, web_search: false });
  });

  it("adds declarations without touching unrelated keys or the search-tool flag", () => {
    const merged = mergeToolTypeMetadata(
      JSON.stringify({ upstream_model: "gpt", supports_search_tool: false, experimental_supported_tools: ["clock"] }),
      { namespace: true, custom: true, web_search: true },
    );
    expect(JSON.parse(merged!)).toEqual({
      upstream_model: "gpt",
      supports_search_tool: false,
      experimental_supported_tools: ["clock", "namespace", "web_search"],
      apply_patch_tool_type: "freeform",
    });
  });

  it("removes form-owned declarations, preserves explicit empty list, and records disabled_tool_types when turned off", () => {
    const merged = mergeToolTypeMetadata(
      JSON.stringify({
        apply_patch_tool_type: "freeform",
        experimental_supported_tools: ["namespace", "custom", "web_search", "web_search_preview"],
        multi_agent_version: "v2",
        supports_search_tool: true,
      }),
      { namespace: false, custom: false, web_search: false },
    );
    // namespace and web_search stay granted by advanced keys; custom was genuinely turned off;
    // explicit experimental_supported_tools list stays [] rather than silently reverting to inheritance.
    expect(JSON.parse(merged!)).toEqual({
      experimental_supported_tools: [],
      multi_agent_version: "v2",
      supports_search_tool: true,
      disabled_tool_types: ["custom"],
    });
  });

  it("preserves explicit empty experimental_supported_tools when enabling an unrelated tool", () => {
    const merged = mergeToolTypeMetadata(JSON.stringify({ experimental_supported_tools: [] }), { custom: true });
    expect(JSON.parse(merged!)).toEqual({
      experimental_supported_tools: [],
      apply_patch_tool_type: "freeform",
    });
  });

  it("keeps inheriting rows free of experimental_supported_tools on disable, re-enable, and reset-to-auto", () => {
    const disabled = mergeToolTypeMetadata(null, { web_search: false }, { explicitDisable: { web_search: true } });
    expect(JSON.parse(disabled!)).toEqual({ disabled_tool_types: ["web_search"] });

    const states = sourceToolTypeStates([{ rawMetadataJson: disabled }]);
    expect(states.enabled).toEqual({ namespace: false, custom: false, web_search: false });
    expect(states.disabled).toEqual({ namespace: false, custom: false, web_search: true });
    expect(states.states).toEqual({ namespace: "inherit", custom: "inherit", web_search: "disabled" });

    // Re-enabling writes additive enabled_tool_types rather than replacing inherited experimental_supported_tools.
    const reEnabled = mergeToolTypeMetadata(disabled, { web_search: true });
    expect(JSON.parse(reEnabled!)).toEqual({ enabled_tool_types: ["web_search"] });
    expect(sourceToolTypeStates([{ rawMetadataJson: reEnabled }]).states.web_search).toBe("enabled");

    // Resetting to Auto removes the form-owned override and returns to pure inheritance.
    const reset = mergeToolTypeMetadata(reEnabled, { web_search: false }, { resetToInherit: { web_search: true } });
    expect(reset).toBeNull();
  });

  it("records inherit_tool_types when resetting a legacy list-backed tool to Auto and keeps unrelated entries", () => {
    const legacy = JSON.stringify({ experimental_supported_tools: ["web_search", "clock"] });
    const reset = mergeToolTypeMetadata(legacy, { web_search: false }, { resetToInherit: { web_search: true } });
    expect(JSON.parse(reset!)).toEqual({
      experimental_supported_tools: ["clock"],
      inherit_tool_types: ["web_search"],
    });
    const states = sourceToolTypeStates([{ rawMetadataJson: reset }]);
    expect(states.states.web_search).toBe("inherit");
    expect(states.states.namespace).toBe("excluded");
    expect(states.states.custom).toBe("excluded");

    // A replacement list omitting web_search is distinct from one with inherit_tool_types: ["web_search"].
    const excludedOnly = JSON.stringify({ experimental_supported_tools: ["clock"] });
    expect(sourceToolTypeStates([{ rawMetadataJson: excludedOnly }]).states.web_search).toBe("excluded");
    expect(
      sourceToolTypeStates([{ rawMetadataJson: excludedOnly }, { rawMetadataJson: reset }]).states.web_search,
    ).toBe("mixed");

    const reEnabled = mergeToolTypeMetadata(reset, { web_search: true });
    expect(JSON.parse(reEnabled!)).toEqual({
      experimental_supported_tools: ["clock", "web_search"],
    });
  });

  it("extracts unanimous non-dashboard experimental_supported_tools entries across existing models", () => {
    expect(
      unanimousExtraExperimentalTools([
        raw({ experimental_supported_tools: ["tool_search", "clock", "web_search", "only_first"] }),
        raw({ experimental_supported_tools: ["clock", "tool_search", "namespace"] }),
      ]),
    ).toEqual(["tool_search", "clock"]);
    expect(
      unanimousExtraExperimentalTools([
        raw({ experimental_supported_tools: ["namespace", "custom", "web_search"] }),
      ]),
    ).toEqual([]);
    expect(unanimousExtraExperimentalTools([])).toBeNull();
    expect(
      unanimousExtraExperimentalTools([raw({ experimental_supported_tools: ["clock"] }), raw(null)]),
    ).toBeNull();
  });

  it("reports mixed state when models have opposing explicit policies instead of inherit", () => {
    const states = sourceToolTypeStates([
      raw({ disabled_tool_types: ["custom"] }),
      raw({ apply_patch_tool_type: "freeform" }),
    ]);
    expect(states.enabled.custom).toBe(false);
    expect(states.disabled.custom).toBe(false);
    expect(states.states.custom).toBe("mixed");
    expect(states.states.namespace).toBe("inherit");
    expect(states.states.web_search).toBe("inherit");
  });

  it("carries touched tool opt-out through reducer and modelInputsFromForm", () => {
    const parsed = schema.parse({
      name: "source",
      baseUrl: "https://example.test/v1",
      apiKey: "",
      models: [newModelRow("vip/gpt-6.2-astra")],
    });
    const toggledOn = modelSourceDraftReducer(initialModelSourceDraft, {
      toolTypes: { ...initialModelSourceDraft.toolTypes, web_search: true },
    });
    const toggledOff = modelSourceDraftReducer(toggledOn, {
      toolTypes: { ...toggledOn.toolTypes, web_search: false },
    });
    expect(toggledOff.toolTypeStates.web_search).toBe("disabled");
    expect(toggledOff.toolTypeStates.namespace).toBe("inherit");
    const [model] = modelInputsFromForm(parsed, toggledOff);
    expect(JSON.parse(model.rawMetadataJson!)).toEqual({ disabled_tool_types: ["web_search"] });
  });

  it("returns the stored metadata unchanged when no toggle changed", () => {
    const stored = '{"experimental_supported_tools":[],"x":1}';
    expect(mergeToolTypeMetadata(stored, {})).toBe(stored);
    expect(mergeToolTypeMetadata(null, { namespace: false })).toBeNull();
  });
});

describe("model-source sub-agent policy metadata", () => {
  it("adds and removes the block flag without touching other keys", () => {
    const blocked = mergeSubagentMetadata(JSON.stringify({ upstream_model: "gpt" }), false);
    expect(JSON.parse(blocked!)).toEqual({ upstream_model: "gpt", block_subagents: true });
    expect(JSON.parse(mergeSubagentMetadata(blocked, true)!)).toEqual({ upstream_model: "gpt" });
    expect(mergeSubagentMetadata(JSON.stringify({ block_subagents: true }), true)).toBeNull();
  });

  it("returns stored metadata unchanged when the policy already matches", () => {
    const stored = '{"x":1}';
    expect(mergeSubagentMetadata(stored, true)).toBe(stored);
    expect(mergeSubagentMetadata(null, true)).toBeNull();
  });

  it("writes the flag for rows created with sub-agents off", () => {
    const parsed = schema.parse({
      name: "source",
      baseUrl: "https://example.test/v1",
      apiKey: "",
      models: [{ ...newModelRow("blocked"), subagentsAllowed: false }, newModelRow("open")],
    });
    const [blocked, open] = modelInputsFromForm(parsed, initialModelSourceDraft);
    expect(JSON.parse(blocked.rawMetadataJson!)).toEqual({ block_subagents: true });
    expect(open.rawMetadataJson).toBeNull();
  });
});

describe("model-source Fast mode metadata", () => {
  const fastTier = { id: "priority", name: "Fast", description: "Priority processing" };

  it("adds and removes both tier keys without touching other keys", () => {
    const fast = mergeFastModeMetadata(JSON.stringify({ upstream_model: "gpt" }), true);
    expect(JSON.parse(fast!)).toEqual({
      upstream_model: "gpt",
      service_tiers: [fastTier],
      additional_speed_tiers: ["fast"],
    });
    expect(JSON.parse(mergeFastModeMetadata(fast, false)!)).toEqual({ upstream_model: "gpt" });
    expect(mergeFastModeMetadata(JSON.stringify({ additional_speed_tiers: ["Fast"] }), false)).toBeNull();
  });

  it("keeps other tiers when switching", () => {
    const flex = { id: "flex", name: "Flex", description: "Cheaper" };
    const stored = JSON.stringify({ service_tiers: [flex], additional_speed_tiers: ["slow"] });
    expect(JSON.parse(mergeFastModeMetadata(stored, true)!)).toEqual({
      service_tiers: [flex, fastTier],
      additional_speed_tiers: ["slow", "fast"],
    });

    const custom = { id: "priority", name: "Fast", description: "2x speed, increased usage" };
    const turnedOff = mergeFastModeMetadata(
      JSON.stringify({ service_tiers: [custom, flex], additional_speed_tiers: ["fast"], default_service_tier: "priority" }),
      false,
    );
    expect(JSON.parse(turnedOff!)).toEqual({ service_tiers: [flex] });
  });

  it("returns stored metadata unchanged when the switch already matches", () => {
    const stored = '{"service_tiers":[{"id":"priority","description":"2x speed, increased usage"}],"x":1}';
    expect(mergeFastModeMetadata(stored, true)).toBe(stored);
    expect(mergeFastModeMetadata('{"additional_speed_tiers":["fast"]}', true)).toBe('{"additional_speed_tiers":["fast"]}');
    expect(mergeFastModeMetadata('{"x":1}', false)).toBe('{"x":1}');
    expect(mergeFastModeMetadata(null, false)).toBeNull();
  });

  it("leaves new rows without Fast and writes it for rows switched on", () => {
    const parsed = schema.parse({
      name: "source",
      baseUrl: "https://example.test/v1",
      apiKey: "",
      models: [newModelRow("plain"), { ...newModelRow("fast"), fastMode: true }],
    });
    const [plain, fast] = modelInputsFromForm(parsed, initialModelSourceDraft);
    expect(plain.rawMetadataJson).toBeNull();
    expect(JSON.parse(fast.rawMetadataJson!)).toEqual({ service_tiers: [fastTier], additional_speed_tiers: ["fast"] });
  });
});

describe("modelsMissingContextWindow", () => {
  it("lists only enabled models without a context window", () => {
    expect(
      modelsMissingContextWindow([
        { model: "http/gpt-6-astra", contextWindow: null, isEnabled: true },
        { model: "http/gpt-6-sol", contextWindow: 272000, isEnabled: true },
        { model: "http/old", contextWindow: null, isEnabled: false },
      ]),
    ).toEqual(["http/gpt-6-astra"]);
  });
});

describe("model-source per-row context window", () => {
  const values = { name: "source", baseUrl: "https://example.test/v1", apiKey: "" };
  const row = (model: string, contextWindow: string, upstreamModel = "") => ({
    ...newModelRow(model, upstreamModel),
    contextWindow,
  });

  it.each([
    ["", null],
    ["   ", null],
    ["1", 1],
    [" 4096 ", 4096],
    ["0131072", 131072],
    ["2147483647", 2147483647],
    ["0", undefined],
    ["2147483648", undefined],
    ["32,768", undefined],
    ["1e5", undefined],
    ["1.5", undefined],
    ["128k", undefined],
    ["-5", undefined],
  ])("parses %j as %j", (input, expected) => {
    expect(parseContextWindowInput(input)).toBe(expected);
  });

  it("rejects an invalid context window on its own row", () => {
    const result = schema.safeParse({ ...values, models: [row("a", "272000"), row("b", "128k")] });
    expect(result.success).toBe(false);
    expect(result.error?.issues).toEqual([
      expect.objectContaining({ path: ["models", 1, "contextWindow"], message: "modelSources.validation.contextWindowInvalid" }),
    ]);
  });

  it("loads and saves each model's own context window", () => {
    const base = { id: 1, sourceId: "s", displayName: null, maxOutputTokens: null, supportsStreaming: true, supportsTools: false,
      supportsVision: false, inputPer1M: null, cachedInputPer1M: null, outputPer1M: null, audioPerMinute: null,
      rawMetadataJson: null, isEnabled: true, createdAt: "", updatedAt: "" } satisfies Omit<ModelSourceModel, "model" | "contextWindow">;
    const source = { models: [
      { ...base, model: "m0", contextWindow: 131072 },
      { ...base, model: "m1", contextWindow: null },
    ] } as unknown as ModelSource;
    const rows = modelRowsFromSource(source);
    expect(rows.map((r) => r.contextWindow)).toEqual(["131072", ""]);

    const parsed = schema.parse({ ...values, models: [rows[0], { ...rows[1], contextWindow: " 500000 " }, row("m2", "")] });
    expect(modelInputsFromForm(parsed, initialModelSourceDraft).map((model) => [model.model, model.contextWindow])).toEqual([
      ["m0", 131072],
      ["m1", 500000],
      ["m2", null],
    ]);
  });

  it("starts a new row empty unless given a context window", () => {
    expect(newModelRow("a").contextWindow).toBe("");
    expect(newModelRow("a", "", undefined, "272000").contextWindow).toBe("272000");
  });

  it("seeds pasted rows from the stored model, then the upstream target, then the shared value", () => {
    const entries = parseBulkModelEntries("m0, alias=m1, fresh")!;
    const stored = [row("m0", "131072"), row("m1", "")];
    // m0 and m1 were removed from the form; the remaining rows share 256000.
    const existing = [row("keep-a", "256000"), row("keep-b", " 256000")];
    expect(bulkModelRows(existing, entries, stored).map((r) => [r.model, r.contextWindow])).toEqual([
      ["m0", "131072"],
      ["alias", ""],
      ["fresh", "256000"],
    ]);
  });

  it("seeds nothing shared when rows differ or are invalid", () => {
    const entries = parseBulkModelEntries("fresh")!;
    expect(bulkModelRows([row("a", "131072"), row("b", "256000")], entries)[0].contextWindow).toBe("");
    expect(bulkModelRows([row("a", "128k"), row("b", "128k")], entries)[0].contextWindow).toBe("");
  });
});
