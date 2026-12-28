import { z } from "zod";
import type { TFunction } from "i18next";

import type {
  ModelSource,
  ModelSourceModelInput,
} from "@/features/model-sources/schemas";

export function createModelSourceFormSchema(t: TFunction) {
  return z.object({
    name: z.string().min(1, t("modelSources.validation.nameRequired")),
    baseUrl: z.string().min(1, t("modelSources.validation.baseUrlRequired")),
    apiKey: z.string(),
    models: z.string().min(1, t("modelSources.validation.modelsRequired")),
  });
}

export const modelSourceFormSchema = z.object({
  name: z.string().min(1, "Name is required"),
  baseUrl: z.string().min(1, "Base URL is required"),
  apiKey: z.string(),
  models: z.string().min(1, "At least one model is required"),
});

export type ModelSourceFormValues = z.infer<typeof modelSourceFormSchema>;

export type ReasoningDraft = {
  supportsReasoning: boolean;
  effortsInput: string;
  defaultEffort: string;
};

export const emptyReasoningDraft: ReasoningDraft = {
  supportsReasoning: false,
  effortsInput: "",
  defaultEffort: "",
};

// Per-model settings the dialogs apply uniformly across every model ID entered
// for the source, except reasoning and context window, which are keyed by model ID. Pricing is USD
// per 1M tokens; blank means "unknown" (cost settles at $0 for that model).
export type ModelSourceDraft = {
  supportsChatCompletions: boolean;
  supportsResponses: boolean;
  supportsAudioTranscriptions: boolean;
  supportsEmbeddings: boolean;
  supportsStreaming: boolean;
  supportsTools: boolean;
  supportsVision: boolean;
  reasoningByModel: Map<string, ReasoningDraft>;
  contextWindowByModel: Map<string, string>;
  maxOutputTokens: string;
  inputPer1M: string;
  cachedInputPer1M: string;
  outputPer1M: string;
  audioPerMinute: string;
};

export const initialModelSourceDraft: ModelSourceDraft = {
  supportsChatCompletions: true,
  supportsResponses: false,
  supportsAudioTranscriptions: false,
  supportsEmbeddings: false,
  supportsStreaming: true,
  supportsTools: false,
  supportsVision: false,
  reasoningByModel: new Map(),
  contextWindowByModel: new Map(),
  maxOutputTokens: "",
  inputPer1M: "",
  cachedInputPer1M: "",
  outputPer1M: "",
  audioPerMinute: "",
};

export type ModelSourceDraftPatch =
  | Partial<ModelSourceDraft>
  | ((state: ModelSourceDraft) => Partial<ModelSourceDraft>);

export function modelSourceDraftReducer(
  state: ModelSourceDraft,
  patch: ModelSourceDraftPatch,
): ModelSourceDraft {
  return { ...state, ...(typeof patch === "function" ? patch(state) : patch) };
}

// The column is a database Integer; PostgreSQL rejects anything wider.
const MAX_CONTEXT_WINDOW = 2_147_483_647;

// Blank means "not configured" (null); undefined means the text is not a valid window.
export function parseContextWindowInput(value: string): number | null | undefined {
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (!/^\d+$/.test(trimmed)) return undefined;
  const parsed = Number(trimmed);
  return parsed >= 1 && parsed <= MAX_CONTEXT_WINDOW ? parsed : undefined;
}

// First model whose context window text is invalid. A model whose text still equals
// its initial text keeps its stored value, so it is not checked again.
export function invalidContextWindowModel(
  models: string[],
  inputs: Map<string, string>,
  initialInputs: Map<string, string> = new Map(),
): string | undefined {
  return models.find((model) => {
    const input = inputs.get(model) ?? "";
    return input !== (initialInputs.get(model) ?? "") && parseContextWindowInput(input) === undefined;
  });
}

function parsePositiveInt(value: string): number | undefined {
  const trimmed = value.trim();
  if (!trimmed) return undefined;
  const parsed = Number.parseInt(trimmed, 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : undefined;
}

function parseNonNegativeFloat(value: string): number | undefined {
  const trimmed = value.trim();
  if (!trimmed) return undefined;
  const parsed = Number.parseFloat(trimmed);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : undefined;
}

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

// The catalog trims and lowercases both sides when it matches the default.
function findReasoningEffort(reasoningEfforts: string[], effort: string): string | undefined {
  const wanted = effort.trim().toLowerCase();
  return reasoningEfforts.find((candidate) => candidate.toLowerCase() === wanted);
}

export function normalizeDefaultReasoningEffort(
  reasoningEfforts: string[],
  defaultReasoningEffort: string,
): string {
  return findReasoningEffort(reasoningEfforts, defaultReasoningEffort) ?? reasoningEfforts[0] ?? "";
}

function reasoningEffortOf(level: unknown): string {
  const effort =
    typeof level === "object" && level !== null ? (level as Record<string, unknown>).effort : level;
  return typeof effort === "string" ? normalizeReasoningEffort(effort) : "";
}

export function splitModelIds(value: string): string[] {
  return value
    .split(/[\n,]/)
    .map((model) => model.trim())
    .filter(Boolean);
}

// The backend has no first-class reasoning column; the flag lives in the
// model's raw metadata JSON, which the proxy reads to pass reasoning fields
// through and to advertise supports_reasoning in /v1/models. Merge it into
// any raw metadata the model already carries so other keys survive edits.
export function mergeReasoningMetadata(
  existing: string | null | undefined,
  supportsReasoning: boolean,
  reasoningEfforts: string[] = [],
  defaultReasoningEffort = "",
): string | null {
  let metadata: Record<string, unknown> = {};
  if (existing) {
    try {
      const parsed: unknown = JSON.parse(existing);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        metadata = parsed as Record<string, unknown>;
      }
    } catch {
      metadata = {};
    }
  }
  if (supportsReasoning) {
    metadata.supports_reasoning = true;
    if (reasoningEfforts.length > 0) {
      const declaredLevels: unknown[] = Array.isArray(metadata.supported_reasoning_levels)
        ? metadata.supported_reasoning_levels
        : [];
      // Keep a retained level as stored, so its description survives the edit.
      metadata.supported_reasoning_levels = reasoningEfforts.map(
        (effort) => declaredLevels.find((level) => reasoningEffortOf(level) === effort) ?? effort,
      );
      metadata.default_reasoning_level = normalizeDefaultReasoningEffort(
        reasoningEfforts,
        defaultReasoningEffort,
      );
    } else {
      delete metadata.supported_reasoning_levels;
      delete metadata.default_reasoning_level;
    }
  } else {
    delete metadata.supports_reasoning;
    delete metadata.supported_reasoning_levels;
    delete metadata.default_reasoning_level;
  }
  return Object.keys(metadata).length > 0 ? JSON.stringify(metadata) : null;
}

export function modelInputsFromForm(
  values: ModelSourceFormValues,
  draft: ModelSourceDraft,
): ModelSourceModelInput[] {
  const maxOutputTokens = parsePositiveInt(draft.maxOutputTokens);
  const inputPer1M = parseNonNegativeFloat(draft.inputPer1M);
  const cachedInputPer1M = parseNonNegativeFloat(draft.cachedInputPer1M);
  const outputPer1M = parseNonNegativeFloat(draft.outputPer1M);
  const audioPerMinute = parseNonNegativeFloat(draft.audioPerMinute);
  return splitModelIds(values.models).map((model) => ({
    model,
    displayName: model,
    contextWindow: parseContextWindowInput(draft.contextWindowByModel.get(model) ?? "") ?? null,
    maxOutputTokens,
    supportsStreaming: draft.supportsStreaming,
    supportsTools: draft.supportsTools,
    supportsVision: draft.supportsVision,
    inputPer1M: inputPer1M ?? null,
    cachedInputPer1M: cachedInputPer1M ?? null,
    outputPer1M: outputPer1M ?? null,
    audioPerMinute: audioPerMinute ?? null,
    rawMetadataJson: reasoningMetadataForModel(null, draft.reasoningByModel.get(model)),
    isEnabled: true,
  }));
}

function numberToInput(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

function parseReasoningMetadata(rawMetadataJson: string | null): ReasoningDraft {
  if (!rawMetadataJson) return emptyReasoningDraft;
  try {
    const parsed: unknown = JSON.parse(rawMetadataJson);
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
      return emptyReasoningDraft;
    }
    const metadata = parsed as Record<string, unknown>;
    const efforts = Array.isArray(metadata.supported_reasoning_levels)
      ? dedupeReasoningEfforts(metadata.supported_reasoning_levels.map(reasoningEffortOf))
      : [];
    const storedDefault = metadata.default_reasoning_level;
    return {
      supportsReasoning: metadata.supports_reasoning === true,
      effortsInput: efforts.join(", "),
      defaultEffort:
        (typeof storedDefault === "string" && findReasoningEffort(efforts, storedDefault)) || "",
    };
  } catch {
    return emptyReasoningDraft;
  }
}

// Returns the stored string itself when the draft holds what is already stored,
// so saving one model never rewrites another model's metadata.
export function reasoningMetadataForModel(
  stored: string | null,
  draft: ReasoningDraft = emptyReasoningDraft,
): string | null {
  const initial = parseReasoningMetadata(stored);
  const efforts = parseReasoningEffortsInput(draft.effortsInput);
  const unchanged = draft.supportsReasoning
    ? initial.supportsReasoning &&
      initial.defaultEffort === draft.defaultEffort &&
      parseReasoningEffortsInput(initial.effortsInput).join() === efforts.join()
    : !initial.supportsReasoning;
  return unchanged
    ? stored
    : mergeReasoningMetadata(stored, draft.supportsReasoning, efforts, draft.defaultEffort);
}

// Derive the draft from an existing source. Apart from reasoning and context window, the create UI
// applies one set of per-model settings to every model, so editing mirrors that
// by reading the first model's values as the representative settings.
export function draftFromSource(source: ModelSource): ModelSourceDraft {
  const firstModel = source.models[0];
  return {
    supportsChatCompletions: source.supportsChatCompletions,
    supportsResponses: source.supportsResponses,
    supportsAudioTranscriptions: source.supportsAudioTranscriptions,
    supportsEmbeddings: source.supportsEmbeddings,
    supportsStreaming: firstModel?.supportsStreaming ?? true,
    supportsTools: firstModel?.supportsTools ?? false,
    supportsVision: firstModel?.supportsVision ?? false,
    reasoningByModel: new Map(
      source.models.map((model) => [model.model, parseReasoningMetadata(model.rawMetadataJson)]),
    ),
    contextWindowByModel: new Map(
      source.models.map((model) => [model.model, numberToInput(model.contextWindow)]),
    ),
    maxOutputTokens: numberToInput(firstModel?.maxOutputTokens),
    inputPer1M: numberToInput(firstModel?.inputPer1M),
    cachedInputPer1M: numberToInput(firstModel?.cachedInputPer1M),
    outputPer1M: numberToInput(firstModel?.outputPer1M),
    audioPerMinute: numberToInput(firstModel?.audioPerMinute),
  };
}

export function modelIdsToInput(source: ModelSource): string {
  return source.models.map((model) => model.model).join(", ");
}
