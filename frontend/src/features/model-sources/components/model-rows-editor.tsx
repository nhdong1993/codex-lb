import { useState } from "react";
import { ClipboardList, Plus, Search, Trash2 } from "lucide-react";
import { useFieldArray, useFormState, useWatch, type Control } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { FormControl, FormField, FormItem, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  bulkModelRows,
  findReasoningEffort,
  newModelRow,
  parseBulkModelEntries,
  parseReasoningEffortsInput,
  sharedReasoning,
  type ModelRow,
  type ModelSourceFormValues,
  type RowReasoning,
} from "@/features/model-sources/components/model-source-form";

const FILTER_MIN_ROWS = 6;
// Fixed switch/button columns keep the header aligned with every row.
const ROW_GRID = "grid grid-cols-[2.25rem_minmax(0,1fr)_minmax(0,1fr)_5rem_3.75rem_3.75rem_2rem] gap-2";
const BULK_INPUT_ID = "model-source-bulk-models";

const REASONING_STATES = [
  ["auto", "modelSources.models.reasoningAuto"] as const,
  ["on", "modelSources.models.reasoningOn"] as const,
  ["off", "modelSources.models.reasoningOff"] as const,
];

type ModelRowsEditorProps = {
  control: Control<ModelSourceFormValues>;
};

export function ModelRowsEditor({ control }: ModelRowsEditorProps) {
  const { t } = useTranslation();
  const { fields, append, remove } = useFieldArray({ control, name: "models" });
  const rows = useWatch({ control, name: "models" });
  const { errors, defaultValues } = useFormState({ control, name: "models" });
  const [filter, setFilter] = useState("");
  const [bulkOpen, setBulkOpen] = useState(false);
  const [bulkText, setBulkText] = useState("");
  const [bulkInvalid, setBulkInvalid] = useState(false);

  const needle = filter.trim().toLowerCase();
  const visibleRows = fields
    .map((field, index) => ({ field, index }))
    .filter(({ index }) => {
      const row = rows[index];
      return (
        !needle ||
        (row !== undefined &&
          (row.model.toLowerCase().includes(needle) || row.upstreamModel.toLowerCase().includes(needle)))
      );
    });
  const enabledCount = rows.filter((row) => row.isEnabled).length;
  const listError = errors.models?.root?.message ?? errors.models?.message;

  const addRow = () => {
    setFilter("");
    append(newModelRow("", "", sharedReasoning(rows)));
  };

  const applyBulk = () => {
    const entries = parseBulkModelEntries(bulkText);
    if (!entries) {
      setBulkInvalid(true);
      return;
    }
    // Pasting into a fresh form replaces its untouched blank rows.
    const blankRows = rows.flatMap((row, index) => (!row.model.trim() && row.originModel === null ? [index] : []));
    const added = bulkModelRows(rows, entries, (defaultValues?.models ?? []) as ModelRow[]);
    remove(blankRows);
    append(added, { shouldFocus: false });
    setFilter("");
    setBulkText("");
    setBulkInvalid(false);
    setBulkOpen(false);
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <div className="text-sm font-medium">{t("modelSources.models.title")}</div>
          <p className="text-xs text-muted-foreground">{t("modelSources.models.description")}</p>
          <p className="text-xs text-muted-foreground">{t("modelSources.models.reasoningDescription")}</p>
          <p className="text-xs text-muted-foreground">{t("modelSources.models.subagentsDescription")}</p>
          <p className="text-xs text-muted-foreground">{t("modelSources.models.fastModeDescription")}</p>
        </div>
        <span className="text-xs text-muted-foreground">
          {t("modelSources.models.count", { count: rows.length, enabled: enabledCount })}
        </span>
      </div>

      {/* Stay visible while a filter is active, even after deletions shrink the list. */}
      {fields.length >= FILTER_MIN_ROWS || filter ? (
        <div className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            placeholder={t("modelSources.models.filter")}
            aria-label={t("modelSources.models.filter")}
            className="pl-8"
            autoComplete="off"
          />
        </div>
      ) : null}

      {/* Narrow screens scroll the table sideways so the ID inputs stay usable;
          inline-size containment keeps the table from widening the dialog. */}
      <div className="overflow-x-auto rounded-md border [contain:inline-size]">
        <div className="min-w-[40rem]">
          <div className={`${ROW_GRID} items-center border-b bg-muted/40 px-2 py-1.5 text-xs font-medium text-muted-foreground`}>
            <span>{t("modelSources.models.enabled")}</span>
            <span>{t("modelSources.models.modelId")}</span>
            <span>{t("modelSources.models.upstreamModel")}</span>
            <span>{t("modelSources.capabilities.reasoning")}</span>
            <span className="leading-tight">{t("modelSources.models.subagents")}</span>
            <span className="leading-tight">{t("modelSources.models.fastMode")}</span>
            <span />
          </div>
          <div className="max-h-[min(50dvh,28rem)] divide-y overflow-y-auto">
            {visibleRows.map(({ field, index }) => {
              const rowLabel = rows[index]?.model.trim() || `#${index + 1}`;
              return (
                <div key={field.id} className="space-y-1.5 px-2 py-1.5">
                  <div className={`${ROW_GRID} items-start`}>
                    <FormField
                      control={control}
                      name={`models.${index}.isEnabled`}
                      render={({ field: enabledField }) => (
                        <Switch
                          className="mt-2.5"
                          checked={enabledField.value}
                          onCheckedChange={enabledField.onChange}
                          aria-label={t("modelSources.models.enableAria", { model: rowLabel })}
                        />
                      )}
                    />
                    <FormField
                      control={control}
                      name={`models.${index}.model`}
                      render={({ field: modelField }) => (
                        <FormItem className="gap-1">
                          <FormControl>
                            <Input
                              {...modelField}
                              aria-label={t("modelSources.models.modelIdAria", { index: index + 1 })}
                              placeholder="provider/model"
                              autoComplete="off"
                            />
                          </FormControl>
                          <FormMessage className="text-xs" />
                        </FormItem>
                      )}
                    />
                    <FormField
                      control={control}
                      name={`models.${index}.upstreamModel`}
                      render={({ field: upstreamField }) => (
                        <FormItem className="gap-1">
                          <FormControl>
                            <Input
                              {...upstreamField}
                              aria-label={t("modelSources.models.upstreamAria", { index: index + 1 })}
                              placeholder={t("modelSources.models.upstreamPlaceholder")}
                              autoComplete="off"
                            />
                          </FormControl>
                          <FormMessage className="text-xs" />
                        </FormItem>
                      )}
                    />
                    <FormField
                      control={control}
                      name={`models.${index}.reasoning`}
                      render={({ field: reasoningField }) => (
                        <Select
                          value={reasoningField.value.state}
                          onValueChange={(state: RowReasoning["state"]) =>
                            reasoningField.onChange(
                              state === "on" && !parseReasoningEffortsInput(reasoningField.value.effortsInput).length
                                ? { state, effortsInput: "low, medium, high", defaultEffort: "medium" }
                                : { ...reasoningField.value, state },
                            )
                          }
                        >
                          <SelectTrigger
                            className="w-full px-2"
                            aria-label={t("modelSources.models.reasoningAria", { model: rowLabel })}
                          >
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {REASONING_STATES.map(([state, labelKey]) => (
                              <SelectItem key={state} value={state}>
                                {t(labelKey)}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )}
                    />
                    <FormField
                      control={control}
                      name={`models.${index}.subagentsAllowed`}
                      render={({ field: subagentsField }) => (
                        <Switch
                          className="mt-2.5"
                          checked={subagentsField.value}
                          onCheckedChange={subagentsField.onChange}
                          aria-label={t("modelSources.models.subagentsAria", { model: rowLabel })}
                        />
                      )}
                    />
                    <FormField
                      control={control}
                      name={`models.${index}.fastMode`}
                      render={({ field: fastModeField }) => (
                        <Switch
                          className="mt-2.5"
                          checked={fastModeField.value}
                          onCheckedChange={fastModeField.onChange}
                          aria-label={t("modelSources.models.fastModeAria", { model: rowLabel })}
                        />
                      )}
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      className="mt-0.5"
                      disabled={fields.length === 1}
                      onClick={() => remove(index)}
                      aria-label={t("modelSources.models.removeAria", { model: rowLabel })}
                    >
                      <Trash2 />
                    </Button>
                  </div>
                  {rows[index]?.reasoning.state === "on" ? (
                    <FormField
                      control={control}
                      name={`models.${index}.reasoning`}
                      render={({ field: reasoningField }) => (
                        <ReasoningEffortFields
                          model={rowLabel}
                          value={reasoningField.value}
                          onChange={reasoningField.onChange}
                        />
                      )}
                    />
                  ) : null}
                </div>
              );
            })}
            {visibleRows.length === 0 ? (
              <p className="px-2 py-3 text-xs text-muted-foreground">{t("modelSources.models.noMatches")}</p>
            ) : null}
          </div>
        </div>
      </div>
      {listError ? <p className="text-sm text-destructive">{listError}</p> : null}

      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" onClick={addRow}>
          <Plus />
          {t("modelSources.models.add")}
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-expanded={bulkOpen}
          aria-controls={BULK_INPUT_ID}
          onClick={() => setBulkOpen((open) => !open)}
        >
          <ClipboardList />
          {t("modelSources.models.bulkToggle")}
        </Button>
      </div>

      {bulkOpen ? (
        <div className="space-y-2 rounded-md border p-3">
          <label htmlFor={BULK_INPUT_ID} className="block text-xs text-muted-foreground">
            {t("modelSources.models.bulkDescription")}
          </label>
          <textarea
            id={BULK_INPUT_ID}
            value={bulkText}
            onChange={(event) => {
              setBulkText(event.target.value);
              setBulkInvalid(false);
            }}
            aria-invalid={bulkInvalid}
            placeholder={"local-coder\ncd/gpt-6-astra=cd/linxaq"}
            className="border-input placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 aria-invalid:border-destructive min-h-24 w-full rounded-md border bg-transparent px-3 py-2 font-mono text-xs shadow-xs outline-none focus-visible:ring-[3px]"
          />
          {bulkInvalid ? (
            <p className="text-sm text-destructive">{t("modelSources.validation.aliasesInvalid")}</p>
          ) : null}
          <Button type="button" size="sm" onClick={applyBulk} disabled={!bulkText.trim()}>
            {t("modelSources.models.bulkApply")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

type ReasoningEffortFieldsProps = {
  model: string;
  value: RowReasoning;
  onChange: (value: RowReasoning) => void;
};

function ReasoningEffortFields({ model, value, onChange }: ReasoningEffortFieldsProps) {
  const { t } = useTranslation();
  const efforts = parseReasoningEffortsInput(value.effortsInput);
  return (
    <div className="flex items-center gap-2 pr-10 pl-11">
      <span className="shrink-0 text-xs text-muted-foreground">{t("modelSources.models.efforts")}</span>
      <Input
        className="min-w-0 flex-1"
        aria-label={t("modelSources.models.effortsAria", { model })}
        value={value.effortsInput}
        onChange={(event) => onChange({ ...value, effortsInput: event.target.value })}
        placeholder={t("modelSources.fields.reasoningEffortsPlaceholder")}
        autoComplete="off"
      />
      <span className="shrink-0 text-xs text-muted-foreground">{t("modelSources.models.defaultEffort")}</span>
      <Select
        value={findReasoningEffort(efforts, value.defaultEffort) ?? ""}
        onValueChange={(defaultEffort) => {
          // Radix reports "" by itself when the list changes; that is not a choice.
          if (defaultEffort) onChange({ ...value, defaultEffort });
        }}
        disabled={efforts.length === 0}
      >
        <SelectTrigger className="w-36" aria-label={t("modelSources.models.defaultEffortAria", { model })}>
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
    </div>
  );
}
