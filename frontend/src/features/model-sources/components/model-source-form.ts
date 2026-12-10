import { z } from "zod";
import type { TFunction } from "i18next";

import type {
  ModelSource,
  ModelSourceModel,
  ModelSourceModelInput,
} from "@/features/model-sources/schemas";

const MAX_MODEL_ID_LENGTH = 255;

// Mirrors DEFAULT_SOURCE_CONTEXT_WINDOW in app/modules/model_sources/catalog.py:
// the window the model catalog advertises for a source model without one.
export const DEFAULT_SOURCE_CONTEXT_WINDOW = 128_000;

// Enabled models that fall back to DEFAULT_SOURCE_CONTEXT_WINDOW in the catalog.
export function modelsMissingContextWindow(
  models: Pick<ModelSourceModel, "model" | "contextWindow" | "isEnabled">[],
): string[] {
  return models.filter((model) => model.isEnabled && model.contextWindow === null).map((model) => model.model);
}

// One editable model row. ``originModel`` is the stored model the row was
// loaded from, so renaming the public ID keeps that model's settings; rows
// added in the form have no origin. ``subagentsAllowed`` mirrors the absence of
// the proxy's ``block_subagents`` metadata flag; ``fastMode`` mirrors whether
// the model's catalog metadata advertises the priority (Fast) service tier.
export type ModelRow = {
  model: string;
  upstreamModel: string;
  isEnabled: boolean;
  subagentsAllowed: boolean;
  fastMode: boolean;
  originModel: string | null;
};

export function createModelSourceFormSchema(t: TFunction) {
  return z.object({
    name: z.string().min(1, t("modelSources.validation.nameRequired")),
    baseUrl: z.string().min(1, t("modelSources.validation.baseUrlRequired")),
    apiKey: z.string(),
    models: z
      .array(
        z.object({
          model: z.string(),
          upstreamModel: z.string(),
          isEnabled: z.boolean(),
          subagentsAllowed: z.boolean(),
          fastMode: z.boolean(),
          originModel: z.string().nullable(),
        }),
      )
      .min(1, t("modelSources.validation.modelsRequired"))
      .superRefine((rows, ctx) => {
        const seen = new Set<string>();
        rows.forEach((row, index) => {
          const model = row.model.trim();
          const modelError = !model
            ? t("modelSources.validation.modelIdRequired")
            : model.length > MAX_MODEL_ID_LENGTH
              ? t("modelSources.validation.modelIdTooLong")
              : seen.has(model)
                ? t("modelSources.validation.modelIdDuplicate")
                : null;
          seen.add(model);
          if (modelError) {
            ctx.addIssue({ code: "custom", path: [index, "model"], message: modelError });
          }
          if (row.upstreamModel.trim().length > MAX_MODEL_ID_LENGTH) {
            ctx.addIssue({
              code: "custom",
              path: [index, "upstreamModel"],
              message: t("modelSources.validation.modelIdTooLong"),
            });
          }
        });
      }),
  });
}

export type ModelSourceFormValues = z.infer<ReturnType<typeof createModelSourceFormSchema>>;

export type ModelEntry = { model: string; upstreamModel?: string };

export function newModelRow(model = "", upstreamModel = ""): ModelRow {
  return { model, upstreamModel, isEnabled: true, subagentsAllowed: true, fastMode: false, originModel: null };
}

// Bulk paste keeps the original text syntax: ``model`` or ``alias=upstream``
// entries separated by commas or newlines. Returns null when any entry is
// malformed or a public ID repeats, so the operator can fix the text.
export function parseBulkModelEntries(value: string): ModelEntry[] | null {
  const parts = value.split(/[\n,]/).map((entry) => entry.trim()).filter(Boolean);
  if (!parts.length) return null;
  const entries: ModelEntry[] = [];
  for (const part of parts) {
    const sides = part.split("=").map((side) => side.trim());
    if (sides.length > 2) return null;
    const [model, upstreamModel] = sides;
    if (!model || model.length > MAX_MODEL_ID_LENGTH) return null;
    if (upstreamModel !== undefined && (!upstreamModel || upstreamModel.length > MAX_MODEL_ID_LENGTH)) {
      return null;
    }
    entries.push({ model, ...(upstreamModel !== undefined ? { upstreamModel } : {}) });
  }
  return new Set(entries.map((entry) => entry.model)).size === entries.length ? entries : null;
}

// Rows for pasted entries whose public ID is not already listed.
export function bulkModelRows(existing: ModelRow[], entries: ModelEntry[]): ModelRow[] {
  const present = new Set(existing.map((row) => row.model.trim()));
  return entries
    .filter((entry) => !present.has(entry.model))
    .map((entry) => newModelRow(entry.model, entry.upstreamModel ?? ""));
}

export function modelRowsFromSource(source: ModelSource): ModelRow[] {
  return source.models.map((model) => {
    const metadata = parseMetadata(model.rawMetadataJson);
    const upstream = metadata.upstream_model;
    return {
      model: model.model,
      upstreamModel: typeof upstream === "string" ? upstream.trim() : "",
      isEnabled: model.isEnabled,
      subagentsAllowed: metadata.block_subagents !== true,
      fastMode: advertisesFastMode(metadata),
      originModel: model.model,
    };
  });
}

function parseMetadata(rawMetadataJson: string | null | undefined): Record<string, unknown> {
  if (!rawMetadataJson) return {};
  try {
    const parsed: unknown = JSON.parse(rawMetadataJson);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? { ...(parsed as Record<string, unknown>) }
      : {};
  } catch {
    return {};
  }
}

function serializeMetadata(metadata: Record<string, unknown>): string | null {
  return Object.keys(metadata).length > 0 ? JSON.stringify(metadata) : null;
}

// The proxy refuses Codex sub-agent (spawn_agent) traffic for models carrying
// ``"block_subagents": true`` while still forwarding MCP tools.
export function mergeSubagentMetadata(existing: string | null | undefined, subagentsAllowed: boolean): string | null {
  const metadata = parseMetadata(existing);
  if (subagentsAllowed === (metadata.block_subagents !== true)) return existing ?? null;
  if (subagentsAllowed) delete metadata.block_subagents;
  else metadata.block_subagents = true;
  return serializeMetadata(metadata);
}

// Codex offers Fast, and sends ``service_tier: "priority"``, only for models
// whose catalog entry lists the priority tier: ``service_tiers`` for current
// clients and ``additional_speed_tiers`` for older ones. The proxy copies both
// keys from source metadata into its catalogs. ``fast`` is the alias of
// ``priority``.
const FAST_SERVICE_TIER = { id: "priority", name: "Fast", description: "Priority processing" };
const FAST_SPEED_TIER = "fast";

function isFastTier(value: unknown): boolean {
  return typeof value === "string" && ["fast", "priority"].includes(value.trim().toLowerCase());
}

function isFastServiceTier(entry: unknown): boolean {
  return typeof entry === "object" && entry !== null && isFastTier((entry as Record<string, unknown>).id);
}

function listValue(metadata: Record<string, unknown>, key: string): unknown[] {
  const value = metadata[key];
  return Array.isArray(value) ? value : [];
}

function advertisesFastMode(metadata: Record<string, unknown>): boolean {
  return (
    listValue(metadata, "service_tiers").some(isFastServiceTier) ||
    listValue(metadata, "additional_speed_tiers").some(isFastTier)
  );
}

// Adds or removes only the Fast entries; other tiers and keys are kept, and an
// unchanged switch leaves the stored metadata untouched.
export function mergeFastModeMetadata(existing: string | null | undefined, fastMode: boolean): string | null {
  const metadata = parseMetadata(existing);
  if (fastMode === advertisesFastMode(metadata)) return existing ?? null;
  const serviceTiers = listValue(metadata, "service_tiers");
  const speedTiers = listValue(metadata, "additional_speed_tiers");
  if (fastMode) {
    metadata.service_tiers = [...serviceTiers, FAST_SERVICE_TIER];
    metadata.additional_speed_tiers = [...speedTiers, FAST_SPEED_TIER];
    return serializeMetadata(metadata);
  }
  const keptServiceTiers = serviceTiers.filter((entry) => !isFastServiceTier(entry));
  const keptSpeedTiers = speedTiers.filter((entry) => !isFastTier(entry));
  if (keptServiceTiers.length > 0) metadata.service_tiers = keptServiceTiers;
  else delete metadata.service_tiers;
  if (keptSpeedTiers.length > 0) metadata.additional_speed_tiers = keptSpeedTiers;
  else delete metadata.additional_speed_tiers;
  if (isFastTier(metadata.default_service_tier)) delete metadata.default_service_tier;
  return serializeMetadata(metadata);
}

export function mergeUpstreamModelMetadata(
  existing: string | null | undefined,
  upstreamModel?: string,
): string | null {
  const metadata = parseMetadata(existing);
  if (upstreamModel) metadata.upstream_model = upstreamModel;
  else delete metadata.upstream_model;
  return serializeMetadata(metadata);
}

// Non-function Responses tool types the proxy forwards to a source only when
// the source model declares them (see source_model_supported_tool_types).
// Function tools are always forwarded.
export const SOURCE_TOOL_TYPES = ["namespace", "custom", "web_search"] as const;
export type SourceToolType = (typeof SOURCE_TOOL_TYPES)[number];
export type SourceToolTypeFlags = Record<SourceToolType, boolean>;
export type CapabilityOverrideState = "inherit" | "enabled" | "disabled" | "excluded" | "mixed";
export type SourceToolTypeOverrideStates = Record<SourceToolType, CapabilityOverrideState>;

const NO_SOURCE_TOOL_TYPES: SourceToolTypeFlags = { namespace: false, custom: false, web_search: false };
const INHERIT_SOURCE_TOOL_TYPE_STATES: SourceToolTypeOverrideStates = {
  namespace: "inherit",
  custom: "inherit",
  web_search: "inherit",
};
const WEB_SEARCH_TOOL_TYPES = ["web_search", "web_search_preview"];
const FORM_OWNED_EXPERIMENTAL_TOOLS = new Set(["namespace", "custom", ...WEB_SEARCH_TOOL_TYPES]);

function experimentalTools(metadata: Record<string, unknown>): string[] {
  const value = metadata.experimental_supported_tools;
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

// Non-dashboard experimental_supported_tools entries (such as ``tool_search`` or
// ``clock``) unanimously declared across every existing model of a source.
// Returns ``null`` when there are no existing models or any existing model lacks
// an explicit ``experimental_supported_tools`` list, and ``[]`` when every
// existing model declares an explicit list containing only dashboard-owned tools.
export function unanimousExtraExperimentalTools(
  models: Pick<ModelSourceModel, "rawMetadataJson">[],
): string[] | null {
  if (models.length === 0) return null;
  const lists = models.map((model) => {
    const metadata = parseMetadata(model.rawMetadataJson);
    return Array.isArray(metadata.experimental_supported_tools)
      ? experimentalTools(metadata).filter((item) => !FORM_OWNED_EXPERIMENTAL_TOOLS.has(item.trim().toLowerCase()))
      : null;
  });
  if (lists.some((list) => list === null)) return null;
  const [first, ...rest] = lists as string[][];
  const restSets = rest.map((list) => new Set(list));
  const seen = new Set<string>();
  const result: string[] = [];
  for (const item of first) {
    if (seen.has(item)) continue;
    if (restSets.every((set) => set.has(item))) {
      seen.add(item);
      result.push(item);
    }
  }
  return result;
}

function policyToolTypesFromMetadata(
  metadata: Record<string, unknown>,
  key: "enabled_tool_types" | "disabled_tool_types" | "inherit_tool_types",
): SourceToolType[] {
  const value = metadata[key];
  if (!Array.isArray(value)) return [];
  const result: SourceToolType[] = [];
  for (const item of value) {
    if (typeof item !== "string") continue;
    const normalized = item.trim().toLowerCase();
    const mapped: SourceToolType | null = WEB_SEARCH_TOOL_TYPES.includes(normalized)
      ? "web_search"
      : normalized === "namespace" || normalized === "custom"
        ? normalized
        : null;
    if (mapped && !result.includes(mapped)) result.push(mapped);
  }
  return result;
}

// Declarations the form owns: ``enabled_tool_types``, ``experimental_supported_tools``
// entries, and ``apply_patch_tool_type``.
function declaresToolType(metadata: Record<string, unknown>, type: SourceToolType): boolean {
  if (policyToolTypesFromMetadata(metadata, "enabled_tool_types").includes(type)) return true;
  const declared = experimentalTools(metadata);
  if (type === "namespace") return declared.includes("namespace");
  if (type === "custom") return metadata.apply_patch_tool_type === "freeform" || declared.includes("custom");
  return declared.some((item) => WEB_SEARCH_TOOL_TYPES.includes(item));
}

// Advanced keys that also change Codex's own behavior; the form shows their
// grant but never edits them. ``supports_search_tool`` means "use tool_search"
// to Codex, which hides MCP tools behind a type sources do not receive unless
// supported by the backend.
function grantsToolTypeByAdvancedKey(metadata: Record<string, unknown>, type: SourceToolType): boolean {
  if (type === "namespace") {
    return typeof metadata.multi_agent_version === "string" && metadata.multi_agent_version.trim() !== "";
  }
  if (type === "custom") return metadata.tool_mode === "code_mode_only";
  return metadata.supports_search_tool === true;
}

function modelToolTypeState(
  metadata: Record<string, unknown>,
  type: SourceToolType,
): "enabled" | "disabled" | "excluded" | "inherit" {
  if (grantsToolTypeByAdvancedKey(metadata, type)) return "enabled";
  if (policyToolTypesFromMetadata(metadata, "disabled_tool_types").includes(type)) return "disabled";
  if (declaresToolType(metadata, type)) return "enabled";
  if (
    Array.isArray(metadata.experimental_supported_tools) &&
    !policyToolTypesFromMetadata(metadata, "inherit_tool_types").includes(type)
  ) {
    return "excluded";
  }
  return "inherit";
}

export type SourceToolTypeStates = {
  enabled: SourceToolTypeFlags;
  locked: SourceToolTypeFlags;
  disabled: SourceToolTypeFlags;
  states: SourceToolTypeOverrideStates;
};

// A type counts as forwarded for the source only when every model forwards it.
export function sourceToolTypeStates(models: Pick<ModelSourceModel, "rawMetadataJson">[]): SourceToolTypeStates {
  const metadata = models.map((model) => parseMetadata(model.rawMetadataJson));
  const every = (predicate: (item: Record<string, unknown>) => boolean) =>
    metadata.length > 0 && metadata.every(predicate);
  const enabled = { ...NO_SOURCE_TOOL_TYPES };
  const locked = { ...NO_SOURCE_TOOL_TYPES };
  const disabled = { ...NO_SOURCE_TOOL_TYPES };
  const states = { ...INHERIT_SOURCE_TOOL_TYPE_STATES };
  for (const type of SOURCE_TOOL_TYPES) {
    locked[type] = every((item) => grantsToolTypeByAdvancedKey(item, type));
    const modelStates = metadata.map((item) => modelToolTypeState(item, type));
    const allEnabled = modelStates.length > 0 && modelStates.every((state) => state === "enabled");
    const allDisabled = modelStates.length > 0 && modelStates.every((state) => state === "disabled");
    const allExcluded = modelStates.length > 0 && modelStates.every((state) => state === "excluded");
    const allInherit = modelStates.length === 0 || modelStates.every((state) => state === "inherit");
    enabled[type] = allEnabled;
    disabled[type] = allDisabled;
    states[type] = allEnabled
      ? "enabled"
      : allDisabled
        ? "disabled"
        : allExcluded
          ? "excluded"
          : allInherit
            ? "inherit"
            : "mixed";
  }
  return { enabled, locked, disabled, states };
}

export function mergeToolTypeMetadata(
  existing: string | null | undefined,
  changes: Partial<SourceToolTypeFlags>,
  options?: {
    explicitDisable?: Partial<SourceToolTypeFlags> | boolean;
    resetToInherit?: Partial<SourceToolTypeFlags>;
  },
): string | null {
  const hasReset = Boolean(options?.resetToInherit && Object.values(options.resetToInherit).some(Boolean));
  if (Object.keys(changes).length === 0 && !hasReset) return existing ?? null;
  const metadata = parseMetadata(existing);
  let declared = experimentalTools(metadata);
  const hadDeclaredList = Array.isArray(metadata.experimental_supported_tools);
  let enabled = policyToolTypesFromMetadata(metadata, "enabled_tool_types");
  const hadEnabledList = Array.isArray(metadata.enabled_tool_types);
  let disabled = policyToolTypesFromMetadata(metadata, "disabled_tool_types");
  const hadDisabledList = Array.isArray(metadata.disabled_tool_types);
  let inherited = policyToolTypesFromMetadata(metadata, "inherit_tool_types");
  const hadInheritedList = Array.isArray(metadata.inherit_tool_types);
  const isExplicitDisable = (type: SourceToolType): boolean => {
    if (typeof options?.explicitDisable === "boolean") return options.explicitDisable;
    return Boolean(options?.explicitDisable?.[type]);
  };
  const isReset = (type: SourceToolType): boolean => Boolean(options?.resetToInherit?.[type]);
  const addDeclared = (item: string) => {
    if (!declared.includes(item)) declared = [...declared, item];
  };
  const removeDeclared = (items: string[]) => {
    declared = declared.filter((item) => !items.includes(item));
  };
  const addEnabledPolicy = (type: SourceToolType) => {
    if (!enabled.includes(type)) enabled = [...enabled, type];
  };
  const removeEnabledPolicy = (type: SourceToolType) => {
    enabled = enabled.filter((item) => item !== type);
  };
  const removeDisabledPolicy = (type: SourceToolType) => {
    disabled = disabled.filter((item) => item !== type);
  };
  const addInheritedPolicy = (type: SourceToolType) => {
    if (!inherited.includes(type)) inherited = [...inherited, type];
  };
  const removeInheritedPolicy = (type: SourceToolType) => {
    inherited = inherited.filter((item) => item !== type);
  };
  const markDisabledIfAppropriate = (type: SourceToolType, hadFormDeclaration: boolean) => {
    if (grantsToolTypeByAdvancedKey(metadata, type)) {
      removeDisabledPolicy(type);
      return;
    }
    if (hadFormDeclaration || isExplicitDisable(type)) {
      if (!disabled.includes(type)) disabled = [...disabled, type];
    }
  };
  for (const type of SOURCE_TOOL_TYPES) {
    if (isReset(type)) {
      removeEnabledPolicy(type);
      removeDisabledPolicy(type);
      if (type === "namespace") {
        removeDeclared(["namespace"]);
      } else if (type === "custom") {
        if (metadata.apply_patch_tool_type === "freeform") delete metadata.apply_patch_tool_type;
        removeDeclared(["custom"]);
      } else {
        removeDeclared(WEB_SEARCH_TOOL_TYPES);
      }
      // When the row still carries an explicit experimental_supported_tools list
      // (legacy editor representation), record inherit_tool_types so the backend
      // follows the registry for this tool without discarding unrelated entries.
      if (hadDeclaredList) addInheritedPolicy(type);
      else removeInheritedPolicy(type);
      continue;
    }
    const change = changes[type];
    if (change === undefined) continue;
    removeInheritedPolicy(type);
    if (change) {
      removeDisabledPolicy(type);
      if (type === "custom") {
        removeEnabledPolicy("custom");
        metadata.apply_patch_tool_type = "freeform";
      } else if (hadDeclaredList) {
        // Preserve and edit an already-explicit experimental_supported_tools list in place.
        removeEnabledPolicy(type);
        addDeclared(type);
      } else {
        // Inheriting row: record an additive per-tool grant without materializing
        // experimental_supported_tools (which would replace unrelated inherited tools).
        addEnabledPolicy(type);
      }
    } else {
      const hadFormDeclaration = declaresToolType(metadata, type);
      removeEnabledPolicy(type);
      if (type === "namespace") {
        removeDeclared(["namespace"]);
      } else if (type === "custom") {
        if (metadata.apply_patch_tool_type === "freeform") delete metadata.apply_patch_tool_type;
        removeDeclared(["custom"]);
      } else {
        removeDeclared(WEB_SEARCH_TOOL_TYPES);
      }
      markDisabledIfAppropriate(type, hadFormDeclaration);
    }
  }
  // Keep an explicit experimental_supported_tools list (including []) so editing one
  // toggle never silently turns an explicit list back into registry inheritance.
  if (hadDeclaredList) metadata.experimental_supported_tools = declared;
  else if (declared.length > 0) metadata.experimental_supported_tools = declared;
  if (enabled.length > 0) metadata.enabled_tool_types = enabled;
  else if (hadEnabledList) delete metadata.enabled_tool_types;
  if (disabled.length > 0) metadata.disabled_tool_types = disabled;
  else if (hadDisabledList) delete metadata.disabled_tool_types;
  if (inherited.length > 0) metadata.inherit_tool_types = inherited;
  else if (hadInheritedList) delete metadata.inherit_tool_types;
  return serializeMetadata(metadata);
}

// Per-model settings the dialogs apply uniformly across every model of the
// source. Pricing is USD per 1M tokens; blank means "unknown" (cost settles
// at $0 for that model).
export type ModelSourceDraft = {
  supportsChatCompletions: boolean;
  supportsResponses: boolean;
  supportsResponsesWebsocket: boolean;
  supportsAudioTranscriptions: boolean;
  supportsEmbeddings: boolean;
  supportsStreaming: boolean;
  supportsTools: boolean;
  supportsVision: boolean;
  supportsReasoning: boolean;
  reasoningState: CapabilityOverrideState;
  reasoningTouched: boolean;
  reasoningEffortsInput: string;
  reasoningEfforts: string[];
  defaultReasoningEffort: string;
  toolTypes: SourceToolTypeFlags;
  toolTypeStates: SourceToolTypeOverrideStates;
  toolTypesTouched: SourceToolTypeFlags;
  contextWindow: string;
  maxOutputTokens: string;
  inputPer1M: string;
  cachedInputPer1M: string;
  outputPer1M: string;
  audioPerMinute: string;
};

export const initialModelSourceDraft: ModelSourceDraft = {
  supportsChatCompletions: true,
  supportsResponses: false,
  supportsResponsesWebsocket: false,
  supportsAudioTranscriptions: false,
  supportsEmbeddings: false,
  supportsStreaming: true,
  supportsTools: false,
  supportsVision: false,
  supportsReasoning: false,
  reasoningState: "inherit",
  reasoningTouched: false,
  reasoningEffortsInput: "",
  reasoningEfforts: [],
  defaultReasoningEffort: "",
  toolTypes: NO_SOURCE_TOOL_TYPES,
  toolTypeStates: INHERIT_SOURCE_TOOL_TYPE_STATES,
  toolTypesTouched: NO_SOURCE_TOOL_TYPES,
  contextWindow: "",
  maxOutputTokens: "",
  inputPer1M: "",
  cachedInputPer1M: "",
  outputPer1M: "",
  audioPerMinute: "",
};

export function modelSourceDraftReducer(
  state: ModelSourceDraft,
  patch: Partial<ModelSourceDraft>,
): ModelSourceDraft {
  const next: ModelSourceDraft = { ...state, ...patch };
  if ("supportsReasoning" in patch && patch.supportsReasoning !== undefined) {
    if (!("reasoningTouched" in patch)) {
      next.reasoningTouched = true;
    }
    if (!("reasoningState" in patch)) {
      next.reasoningState = patch.supportsReasoning ? "enabled" : "disabled";
    }
  }
  if ("toolTypes" in patch && patch.toolTypes !== undefined) {
    const nextTouched = { ...state.toolTypesTouched, ...(patch.toolTypesTouched ?? {}) };
    const nextStates = { ...state.toolTypeStates, ...(patch.toolTypeStates ?? {}) };
    for (const type of SOURCE_TOOL_TYPES) {
      if (patch.toolTypes[type] !== state.toolTypes[type]) {
        if (!("toolTypesTouched" in patch)) {
          nextTouched[type] = true;
        }
        if (!("toolTypeStates" in patch)) {
          nextStates[type] = patch.toolTypes[type] ? "enabled" : "disabled";
        }
      }
    }
    next.toolTypesTouched = nextTouched;
    next.toolTypeStates = nextStates;
  }
  return next;
}

export function parsePositiveInt(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number.parseInt(trimmed, 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

export function parseNonNegativeFloat(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number.parseFloat(trimmed);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
}

// The backend has no first-class reasoning column; the flag lives in the
// model's raw metadata JSON, which the proxy reads to pass reasoning fields
// through and to advertise supports_reasoning in /v1/models. Merge it into
// any raw metadata the model already carries so other keys survive edits.
const DEFAULT_REASONING_EFFORTS = ["low", "medium", "high"];

function normalizeReasoningEffort(value: string): string {
  return value.trim();
}

function dedupeReasoningEfforts(values: Iterable<string>): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const value of values) {
    const normalized = normalizeReasoningEffort(value);
    if (!normalized || seen.has(normalized)) continue;
    seen.add(normalized);
    result.push(normalized);
  }
  return result;
}

export function parseReasoningEffortsInput(value: string): string[] {
  return dedupeReasoningEfforts(value.split(/[\n,]/));
}

function normalizeDefaultReasoningEffort(
  reasoningEfforts: string[],
  defaultReasoningEffort: string,
): string {
  const normalizedDefault = normalizeReasoningEffort(defaultReasoningEffort);
  if (normalizedDefault && reasoningEfforts.includes(normalizedDefault)) {
    return normalizedDefault;
  }
  return reasoningEfforts[0] ?? "";
}

export function mergeReasoningMetadata(
  existing: string | null | undefined,
  supportsReasoning: boolean,
  reasoningEfforts: string[] = [],
  defaultReasoningEffort = "",
  options?: { explicitDisable?: boolean; resetToInherit?: boolean },
): string | null {
  const metadata = parseMetadata(existing);
  if (options?.resetToInherit) {
    delete metadata.supports_reasoning;
    delete metadata.supported_reasoning_levels;
    delete metadata.default_reasoning_level;
    return serializeMetadata(metadata);
  }
  if (supportsReasoning) {
    metadata.supports_reasoning = true;
    if (reasoningEfforts.length > 0) {
      metadata.supported_reasoning_levels = reasoningEfforts;
      metadata.default_reasoning_level = normalizeDefaultReasoningEffort(
        reasoningEfforts,
        defaultReasoningEffort,
      );
    } else {
      delete metadata.supported_reasoning_levels;
      delete metadata.default_reasoning_level;
    }
  } else {
    if (options?.explicitDisable || metadata.supports_reasoning === true) {
      metadata.supports_reasoning = false;
    } else if (metadata.supports_reasoning !== false) {
      delete metadata.supports_reasoning;
    }
    delete metadata.supported_reasoning_levels;
    delete metadata.default_reasoning_level;
  }
  return serializeMetadata(metadata);
}

export function modelInputsFromForm(
  values: ModelSourceFormValues,
  draft: ModelSourceDraft,
): ModelSourceModelInput[] {
  const contextWindow = parsePositiveInt(draft.contextWindow);
  const maxOutputTokens = parsePositiveInt(draft.maxOutputTokens);
  const inputPer1M = parseNonNegativeFloat(draft.inputPer1M);
  const cachedInputPer1M = parseNonNegativeFloat(draft.cachedInputPer1M);
  const outputPer1M = parseNonNegativeFloat(draft.outputPer1M);
  const audioPerMinute = parseNonNegativeFloat(draft.audioPerMinute);
  return values.models.map((row) => {
    const model = row.model.trim();
    return {
      model,
      displayName: model,
      contextWindow,
      maxOutputTokens,
      supportsStreaming: draft.supportsStreaming,
      supportsTools: draft.supportsTools,
      supportsVision: draft.supportsVision,
      inputPer1M,
      cachedInputPer1M,
      outputPer1M,
      audioPerMinute,
      rawMetadataJson: mergeUpstreamModelMetadata(
        mergeFastModeMetadata(
          mergeSubagentMetadata(
            mergeToolTypeMetadata(
              mergeReasoningMetadata(
                null,
                draft.supportsReasoning,
                draft.reasoningEfforts,
                draft.defaultReasoningEffort,
                {
                  explicitDisable: !draft.supportsReasoning && draft.reasoningState === "disabled",
                },
              ),
              draft.toolTypes,
              {
                explicitDisable: {
                  namespace: !draft.toolTypes.namespace && draft.toolTypeStates.namespace === "disabled",
                  custom: !draft.toolTypes.custom && draft.toolTypeStates.custom === "disabled",
                  web_search: !draft.toolTypes.web_search && draft.toolTypeStates.web_search === "disabled",
                },
              },
            ),
            row.subagentsAllowed,
          ),
          row.fastMode,
        ),
        row.upstreamModel.trim() || undefined,
      ),
      isEnabled: row.isEnabled,
    };
  });
}

function numberToInput(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

// Derive the shared draft from an existing source. The create UI applies one
// set of per-model settings to every model, so editing mirrors that by reading
// the first model's values as the representative settings.
function parseReasoningMetadata(rawMetadataJson: string | null | undefined): {
  supportsReasoning: boolean;
  reasoningState: CapabilityOverrideState;
  reasoningEffortsInput: string;
  reasoningEfforts: string[];
  defaultReasoningEffort: string;
} {
  const metadata = parseMetadata(rawMetadataJson);
  const supportsReasoning = metadata.supports_reasoning === true;
  const reasoningState: CapabilityOverrideState =
    metadata.supports_reasoning === true
      ? "enabled"
      : metadata.supports_reasoning === false
        ? "disabled"
        : "inherit";
  const declaredLevels = Array.isArray(metadata.supported_reasoning_levels)
    ? dedupeReasoningEfforts(
        metadata.supported_reasoning_levels.flatMap((value): string[] => {
          if (typeof value === "string") return [value];
          if (typeof value !== "object" || value === null || Array.isArray(value)) return [];
          const effort = (value as Record<string, unknown>).effort;
          return typeof effort === "string" ? [effort] : [];
        }),
      )
    : [];
  const reasoningEfforts =
    supportsReasoning && declaredLevels.length === 0 ? DEFAULT_REASONING_EFFORTS : declaredLevels;

  return {
    supportsReasoning,
    reasoningState,
    reasoningEffortsInput: reasoningEfforts.join(", "),
    reasoningEfforts,
    defaultReasoningEffort: normalizeDefaultReasoningEffort(
      reasoningEfforts,
      typeof metadata.default_reasoning_level === "string" ? metadata.default_reasoning_level : "",
    ),
  };
}

export function draftFromSource(source: ModelSource): ModelSourceDraft {
  const firstModel = source.models[0];
  const reasoningMetadata = parseReasoningMetadata(firstModel?.rawMetadataJson);
  const reasoningStates = source.models.map((model) => parseReasoningMetadata(model.rawMetadataJson).reasoningState);
  const allReasoningEnabled = reasoningStates.length > 0 && reasoningStates.every((state) => state === "enabled");
  const allReasoningDisabled = reasoningStates.length > 0 && reasoningStates.every((state) => state === "disabled");
  const allReasoningInherit = reasoningStates.length === 0 || reasoningStates.every((state) => state === "inherit");
  const aggregatedReasoningState: CapabilityOverrideState = allReasoningEnabled
    ? "enabled"
    : allReasoningDisabled
      ? "disabled"
      : allReasoningInherit
        ? "inherit"
        : "mixed";
  const toolStates = sourceToolTypeStates(source.models);
  return {
    supportsChatCompletions: source.supportsChatCompletions,
    supportsResponses: source.supportsResponses,
    supportsResponsesWebsocket: source.supportsResponsesWebsocket,
    supportsAudioTranscriptions: source.supportsAudioTranscriptions,
    supportsEmbeddings: source.supportsEmbeddings,
    supportsStreaming: firstModel?.supportsStreaming ?? true,
    supportsTools: firstModel?.supportsTools ?? false,
    supportsVision: firstModel?.supportsVision ?? false,
    supportsReasoning: aggregatedReasoningState === "enabled",
    reasoningState: aggregatedReasoningState,
    reasoningTouched: false,
    reasoningEffortsInput: aggregatedReasoningState === "enabled" ? reasoningMetadata.reasoningEffortsInput : "",
    reasoningEfforts: aggregatedReasoningState === "enabled" ? reasoningMetadata.reasoningEfforts : [],
    defaultReasoningEffort: aggregatedReasoningState === "enabled" ? reasoningMetadata.defaultReasoningEffort : "",
    toolTypes: toolStates.enabled,
    toolTypeStates: toolStates.states,
    toolTypesTouched: { ...NO_SOURCE_TOOL_TYPES },
    contextWindow: numberToInput(firstModel?.contextWindow),
    maxOutputTokens: numberToInput(firstModel?.maxOutputTokens),
    inputPer1M: numberToInput(firstModel?.inputPer1M),
    cachedInputPer1M: numberToInput(firstModel?.cachedInputPer1M),
    outputPer1M: numberToInput(firstModel?.outputPer1M),
    audioPerMinute: numberToInput(firstModel?.audioPerMinute),
  };
}
