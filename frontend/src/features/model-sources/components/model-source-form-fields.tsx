import { useWatch, type Control } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Checkbox } from "@/components/ui/checkbox";
import { FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PaginationControls } from "@/features/dashboard/components/filters/pagination-controls";
import {
  emptyReasoningDraft,
  normalizeDefaultReasoningEffort,
  parseReasoningEffortsInput,
  splitModelIds,
  type ModelSourceDraft,
  type ModelSourceFormValues,
  type ReasoningDraft,
} from "@/features/model-sources/components/model-source-form";
import { usePagedRows } from "@/hooks/use-paged-rows";

type ModelSourceFormFieldsProps = {
  control: Control<ModelSourceFormValues>;
  draft: ModelSourceDraft;
  updateDraft: (patch: Partial<ModelSourceDraft>) => void;
  apiKeyLabel: string;
  apiKeyPlaceholder?: string;
};

const CAPABILITY_TOGGLES = [
  ["supportsChatCompletions", "modelSources.capabilities.chatCompletions"] as const,
  ["supportsResponses", "modelSources.capabilities.responses"] as const,
  ["supportsAudioTranscriptions", "modelSources.capabilities.audioTranscriptions"] as const,
  ["supportsEmbeddings", "modelSources.capabilities.embeddings"] as const,
  ["supportsStreaming", "modelSources.capabilities.streaming"] as const,
  ["supportsTools", "modelSources.capabilities.tools"] as const,
  ["supportsVision", "modelSources.capabilities.vision"] as const,
];

export function ModelSourceFormFields({
  control,
  draft,
  updateDraft,
  apiKeyLabel,
  apiKeyPlaceholder,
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

      <FormField
        control={control}
        name="models"
        render={({ field }) => (
          <FormItem>
	            <FormLabel>{t("apiKeys.table.models")}</FormLabel>
            <FormControl>
              <Input {...field} placeholder="deepseek-v4-flash, local-coder" autoComplete="off" />
            </FormControl>
            <FormMessage />
          </FormItem>
        )}
      />

      <div className="grid gap-3 sm:grid-cols-2">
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
	        {CAPABILITY_TOGGLES.map(([key, labelKey]) => (
          <label key={key} className="flex items-center gap-2 rounded-md border p-2 text-sm">
            <Checkbox
              checked={draft[key]}
              onCheckedChange={(checked) => updateDraft({ [key]: checked === true })}
            />
	            {t(labelKey)}
          </label>
        ))}
      </div>

      <PerModelFields control={control} draft={draft} updateDraft={updateDraft} />
    </>
  );
}

function PerModelFields({
  control,
  draft,
  updateDraft,
}: Pick<ModelSourceFormFieldsProps, "control" | "draft" | "updateDraft">) {
  const { t } = useTranslation();
  const models = useWatch({ control, name: "models" });
  const { rows, pagination } = usePagedRows([...new Set(splitModelIds(models))]);
  const modelLabel = t("settings.modelCatalogue.table.model");
  const contextLabel = t("modelSources.fields.contextWindow");
  const reasoningLabel = t("modelSources.capabilities.reasoning");
  const effortsLabel = t("modelSources.fields.reasoningEfforts");
  const defaultLabel = t("modelSources.fields.defaultReasoningEffort");
  // One model per row from md up; below it the row stacks and each control shows its label.
  const columns =
    "md:grid md:grid-cols-[minmax(0,1fr)_7rem_4.5rem_minmax(0,1fr)_9rem] md:items-center md:gap-2";

  return (
    <div className="space-y-2">
      <div>
        <div className="text-sm font-medium">{t("modelSources.fields.perModelSettings")}</div>
        <p className="text-xs text-muted-foreground">
          {t("modelSources.fields.perModelSettingsDescription")}
        </p>
      </div>
      {rows.length > 0 ? (
        <div className="rounded-md border">
          <div
            aria-hidden="true"
            className={`sticky top-0 z-10 hidden rounded-t-md border-b bg-background px-3 py-2 text-xs text-muted-foreground ${columns}`}
          >
            <span>{modelLabel}</span>
            <span>{contextLabel}</span>
            <span>{reasoningLabel}</span>
            <span>{effortsLabel}</span>
            <span>{defaultLabel}</span>
          </div>
          <ul className="divide-y">
            {rows.map((model) => {
              const reasoning = draft.reasoningByModel.get(model) ?? emptyReasoningDraft;
              const contextWindow = draft.contextWindowByModel.get(model) ?? "";
              const efforts = parseReasoningEffortsInput(reasoning.effortsInput);
              const update = (patch: Partial<ReasoningDraft>) =>
                updateDraft({
                  reasoningByModel: new Map(draft.reasoningByModel).set(model, { ...reasoning, ...patch }),
                });
              return (
                <li key={model} className={`space-y-2 px-3 py-2 md:min-h-13 md:space-y-0 ${columns}`}>
                  <span className="block min-w-0 text-sm font-medium break-all md:font-normal">{model}</span>
                  <label className="flex items-center gap-2">
                    <span className="w-24 shrink-0 text-xs text-muted-foreground md:hidden">{contextLabel}</span>
                    <Input
                      aria-label={`${contextLabel}: ${model}`}
                      value={contextWindow}
                      onChange={(event) =>
                        updateDraft({
                          contextWindowByModel: new Map(draft.contextWindowByModel).set(model, event.target.value),
                        })
                      }
                      placeholder="e.g. 32768"
                      inputMode="numeric"
                      autoComplete="off"
                    />
                  </label>
                  <label className="flex items-center gap-2 text-sm">
                    <Checkbox
                      aria-label={`${reasoningLabel}: ${model}`}
                      checked={reasoning.supportsReasoning}
                      onCheckedChange={(checked) =>
                        update({
                          supportsReasoning: checked === true,
                          ...(checked === true && efforts.length === 0
                            ? { effortsInput: "low, medium, high", defaultEffort: "medium" }
                            : {}),
                        })
                      }
                    />
                    <span className="md:sr-only">{reasoningLabel}</span>
                  </label>
                  {reasoning.supportsReasoning ? (
                    <>
                      <Input
                        aria-label={`${effortsLabel}: ${model}`}
                        value={reasoning.effortsInput}
                        onChange={(event) =>
                          update({
                            effortsInput: event.target.value,
                            defaultEffort: normalizeDefaultReasoningEffort(
                              parseReasoningEffortsInput(event.target.value),
                              reasoning.defaultEffort,
                            ),
                          })
                        }
                        placeholder={t("modelSources.fields.reasoningEffortsPlaceholder")}
                        autoComplete="off"
                      />
                      <Select
                        value={reasoning.defaultEffort}
                        onValueChange={(value) => update({ defaultEffort: value })}
                        disabled={efforts.length === 0}
                      >
                        <SelectTrigger aria-label={`${defaultLabel}: ${model}`} className="w-full">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {efforts.map((effort) => (
                            <SelectItem key={effort} value={effort}>
                              {effort}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}
      {pagination ? <PaginationControls {...pagination} /> : null}
    </div>
  );
}
