import type { Control } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Checkbox } from "@/components/ui/checkbox";
import { FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ModelRowsEditor } from "@/features/model-sources/components/model-rows-editor";
import type {
  ModelSourceDraft,
  ModelSourceFormValues,
  SourceToolTypeFlags,
} from "@/features/model-sources/components/model-source-form";
import {
  DEFAULT_SOURCE_CONTEXT_WINDOW,
  parseReasoningEffortsInput,
} from "@/features/model-sources/components/model-source-form";
import { SourceToolForwardingFields } from "@/features/model-sources/components/source-tool-forwarding-fields";
import { formatNumber } from "@/utils/formatters";

type ModelSourceFormFieldsProps = {
  control: Control<ModelSourceFormValues>;
  draft: ModelSourceDraft;
  updateDraft: (patch: Partial<ModelSourceDraft>) => void;
  apiKeyLabel: string;
  apiKeyPlaceholder?: string;
  lockedToolTypes?: SourceToolTypeFlags;
};

const CAPABILITY_TOGGLES = [
  ["supportsChatCompletions", "modelSources.capabilities.chatCompletions"] as const,
  ["supportsResponses", "modelSources.capabilities.responses"] as const,
  ["supportsResponsesWebsocket", "modelSources.capabilities.responsesWebsocket"] as const,
  ["supportsAudioTranscriptions", "modelSources.capabilities.audioTranscriptions"] as const,
  ["supportsEmbeddings", "modelSources.capabilities.embeddings"] as const,
  ["supportsStreaming", "modelSources.capabilities.streaming"] as const,
  ["supportsVision", "modelSources.capabilities.vision"] as const,
  ["supportsReasoning", "modelSources.capabilities.reasoning"] as const,
];

const DEFAULT_REASONING_EFFORTS = ["low", "medium", "high"];

export function ModelSourceFormFields({
  control,
  draft,
  updateDraft,
  apiKeyLabel,
  apiKeyPlaceholder,
  lockedToolTypes,
}: ModelSourceFormFieldsProps) {
  const { t } = useTranslation();
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <FormField
          control={control}
          name="name"
          render={({ field }) => (
            <FormItem>
	              <FormLabel>{t("apiKeys.table.name")}</FormLabel>
              <FormControl>
                <Input {...field} autoComplete="off" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />

        <FormField
          control={control}
          name="baseUrl"
          render={({ field }) => (
            <FormItem>
	              <FormLabel>{t("modelSources.fields.baseUrl")}</FormLabel>
              <FormControl>
                <Input {...field} placeholder="https://api.example.com/v1" autoComplete="off" />
              </FormControl>
              <FormMessage />
            </FormItem>
          )}
        />
      </div>

      <FormField
        control={control}
        name="apiKey"
        render={({ field }) => (
          <FormItem>
            <FormLabel>{apiKeyLabel}</FormLabel>
            <FormControl>
              <Input {...field} type="password" autoComplete="new-password" placeholder={apiKeyPlaceholder} />
            </FormControl>
            <FormMessage />
          </FormItem>
        )}
      />

      <ModelRowsEditor control={control} />

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
	          <label className="text-sm font-medium" htmlFor="model-source-context-window">
	            {t("modelSources.fields.contextWindow")}
	          </label>
          <Input
            id="model-source-context-window"
            value={draft.contextWindow}
            onChange={(event) => updateDraft({ contextWindow: event.target.value })}
            placeholder="e.g. 32768"
            inputMode="numeric"
          />
          {draft.contextWindow.trim() ? null : (
            <p className="text-xs text-amber-700 dark:text-amber-300">
              {t("modelSources.fields.contextWindowDefault", {
                tokens: formatNumber(DEFAULT_SOURCE_CONTEXT_WINDOW),
              })}
            </p>
          )}
        </div>
        <div className="space-y-1">
	          <label className="text-sm font-medium">{t("modelSources.fields.maxOutputTokens")}</label>
          <Input
            value={draft.maxOutputTokens}
            onChange={(event) => updateDraft({ maxOutputTokens: event.target.value })}
            placeholder="e.g. 4096"
            inputMode="numeric"
          />
        </div>
      </div>

      <div className="space-y-2">
	        <div className="text-sm font-medium">{t("modelSources.fields.pricing")}</div>
	        <p className="text-xs text-muted-foreground">
	          {t("modelSources.fields.pricingDescription")}
	        </p>
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="space-y-1">
	            <label className="text-xs text-muted-foreground">{t("common.units.input")}</label>
            <Input
              value={draft.inputPer1M}
              onChange={(event) => updateDraft({ inputPer1M: event.target.value })}
              placeholder="0.00"
              inputMode="decimal"
            />
          </div>
          <div className="space-y-1">
	            <label className="text-xs text-muted-foreground">{t("common.units.cached")}</label>
            <Input
              value={draft.cachedInputPer1M}
              onChange={(event) => updateDraft({ cachedInputPer1M: event.target.value })}
              placeholder="0.00"
              inputMode="decimal"
            />
          </div>
          <div className="space-y-1">
	            <label className="text-xs text-muted-foreground">{t("common.units.output")}</label>
            <Input
              value={draft.outputPer1M}
              onChange={(event) => updateDraft({ outputPer1M: event.target.value })}
              placeholder="0.00"
              inputMode="decimal"
            />
          </div>
        </div>
      </div>

      <div className="space-y-2">
	        <div className="text-sm font-medium">{t("modelSources.fields.audioPricing")}</div>
	        <p className="text-xs text-muted-foreground">
	          {t("modelSources.fields.audioPricingDescription")}
	        </p>
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="space-y-1">
	            <label className="text-xs text-muted-foreground">{t("modelSources.fields.perMinute")}</label>
            <Input
              value={draft.audioPerMinute}
              onChange={(event) => updateDraft({ audioPerMinute: event.target.value })}
              placeholder="0.00"
              inputMode="decimal"
            />
          </div>
        </div>
      </div>

      <div className="grid gap-2 sm:grid-cols-2">
        {CAPABILITY_TOGGLES.map(([key, labelKey]) => {
          const label = t(labelKey);
          const reasoningHint =
            key === "supportsReasoning" && !draft.supportsReasoning
              ? draft.reasoningState === "disabled"
                ? t("modelSources.capabilities.reasoningDisabledHint")
                : draft.reasoningState === "mixed"
                  ? t("modelSources.capabilities.mixedHint")
                  : t("modelSources.capabilities.reasoningInheritHint")
              : null;
          const showReasoningReset = key === "supportsReasoning" && draft.reasoningState !== "inherit";
          return (
            <div key={key} className="flex items-start justify-between gap-2 rounded-md border p-2 text-sm">
              <label className="flex cursor-pointer items-start gap-2">
                <Checkbox
                  className="mt-0.5"
                  aria-label={label}
                  checked={draft[key]}
                  onCheckedChange={(checked) =>
                    updateDraft({
                      [key]: checked === true,
                      ...(key === "supportsResponsesWebsocket" && checked === true
                        ? { supportsResponses: true, supportsStreaming: true }
                        : {}),
                      ...((key === "supportsResponses" || key === "supportsStreaming") && checked !== true
                        ? { supportsResponsesWebsocket: false }
                        : {}),
                      ...(key === "supportsReasoning" && checked === true
                        ? {
                            reasoningEffortsInput:
                              draft.reasoningEffortsInput || DEFAULT_REASONING_EFFORTS.join(", "),
                            reasoningEfforts:
                              draft.reasoningEfforts.length > 0
                                ? draft.reasoningEfforts
                                : DEFAULT_REASONING_EFFORTS,
                            defaultReasoningEffort: draft.defaultReasoningEffort || "medium",
                          }
                        : {}),
                    })
                  }
                />
                <span>
                  <span className="block">{label}</span>
                  {reasoningHint ? (
                    <span className="block text-xs text-muted-foreground">{reasoningHint}</span>
                  ) : null}
                </span>
              </label>
              {showReasoningReset ? (
                <button
                  type="button"
                  className="shrink-0 text-xs text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
                  aria-label={t("modelSources.capabilities.resetReasoningAutoAria")}
                  onClick={() =>
                    updateDraft({
                      supportsReasoning: false,
                      reasoningState: "inherit",
                      reasoningTouched: true,
                      reasoningEffortsInput: "",
                      reasoningEfforts: [],
                      defaultReasoningEffort: "",
                    })
                  }
                >
                  {t("modelSources.capabilities.resetToAuto")}
                </button>
              ) : null}
            </div>
          );
        })}
      </div>

      {draft.supportsReasoning ? (
        <div className="space-y-3 rounded-md border p-3">
          <div>
            <div className="text-sm font-medium">{t("modelSources.fields.reasoningEfforts")}</div>
            <p className="text-xs text-muted-foreground">
              {t("modelSources.fields.reasoningEffortsDescription")}
            </p>
          </div>

          <div className="space-y-1">
            <label className="text-xs text-muted-foreground" htmlFor="model-source-reasoning-efforts">
              {t("modelSources.fields.reasoningEfforts")}
            </label>
            <Input
              id="model-source-reasoning-efforts"
              aria-label={t("modelSources.fields.reasoningEfforts")}
              value={draft.reasoningEffortsInput}
              onChange={(event) => {
                const reasoningEffortsInput = event.target.value;
                const reasoningEfforts = parseReasoningEffortsInput(reasoningEffortsInput);
                updateDraft({
                  reasoningEffortsInput,
                  reasoningEfforts,
                  defaultReasoningEffort: reasoningEfforts.includes(draft.defaultReasoningEffort)
                    ? draft.defaultReasoningEffort
                    : (reasoningEfforts[0] ?? ""),
                });
              }}
              placeholder={t("modelSources.fields.reasoningEffortsPlaceholder")}
              autoComplete="off"
            />
          </div>

          <div className="space-y-1">
            <label
              className="text-xs text-muted-foreground"
              htmlFor="model-source-default-reasoning-effort"
            >
              {t("modelSources.fields.defaultReasoningEffort")}
            </label>
            <Select
              value={draft.defaultReasoningEffort}
              onValueChange={(value) => updateDraft({ defaultReasoningEffort: value })}
              disabled={draft.reasoningEfforts.length === 0}
            >
              <SelectTrigger
                id="model-source-default-reasoning-effort"
                aria-label={t("modelSources.fields.defaultReasoningEffort")}
                className="w-full"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {draft.reasoningEfforts.map((effort) => (
                  <SelectItem key={effort} value={effort}>
                    {effort}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
      ) : null}

      <SourceToolForwardingFields draft={draft} updateDraft={updateDraft} lockedToolTypes={lockedToolTypes} />
    </>
  );
}
