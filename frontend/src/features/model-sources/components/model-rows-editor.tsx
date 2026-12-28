import { useState } from "react";
import { ClipboardList, Plus, Search, Trash2 } from "lucide-react";
import { useFieldArray, useFormState, useWatch, type Control } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { FormControl, FormField, FormItem, FormMessage } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import {
  DEFAULT_SOURCE_CONTEXT_WINDOW,
  bulkModelRows,
  findReasoningEffort,
  newModelRow,
  parseBulkModelEntries,
  parseContextWindowInput,
  parseReasoningEffortsInput,
  sharedContextWindow,
  sharedReasoning,
  type ModelRow,
  type ModelSourceFormValues,
  type RowReasoning,
} from "@/features/model-sources/components/model-source-form";
import { formatNumber } from "@/utils/formatters";

const FILTER_MIN_ROWS = 6;
// Fixed switch/button columns keep the header aligned with every row.
const ROW_GRID = "grid grid-cols-[2.25rem_minmax(0,1fr)_minmax(0,1fr)_7rem_6rem_3.75rem_3.75rem_2rem] gap-2";
const BULK_INPUT_ID = "model-source-bulk-models";

const REASONING_STATES = {
  auto: "modelSources.models.reasoningAuto",
  on: "modelSources.models.reasoningOn",
  off: "modelSources.models.reasoningOff",
} as const;

type ModelRowsEditorProps = {
  control: Control<ModelSourceFormValues>;
};

export function ModelRowsEditor({ control }: ModelRowsEditorProps) {
  const { t } = useTranslation();
  const { fields, append, remove } = useFieldArray({ control, name: "models" });
  const rows = useWatch({ control, name: "models" });
  const { errors, defaultValues, submitCount } = useFormState({ control, name: "models" });
  // Each Save clears the filter, so no row error stays hidden behind it.
  const [filterState, setFilterState] = useState({ text: "", submitCount });
  const filter = submitCount === filterState.submitCount ? filterState.text : "";
  const setFilter = (text: string) => setFilterState({ text, submitCount });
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
  const hasBlankContextWindow = rows.some(
    (row) => row.isEnabled && parseContextWindowInput(row.contextWindow) === null,
  );
  const listError = errors.models?.root?.message ?? errors.models?.message;

  const addRow = () => {
    setFilter("");
    append(newModelRow("", "", sharedReasoning(rows), sharedContextWindow(rows)));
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
    // A paste that adds nothing keeps the rows being filled in.
    if (added.length > 0) remove(blankRows);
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
        <div className="min-w-[47.5rem]">
          <div className={`${ROW_GRID} items-center border-b bg-muted/40 px-2 py-1.5 text-xs font-medium text-muted-foreground`}>
            <span>{t("modelSources.models.enabled")}</span>
            <span>{t("modelSources.models.modelId")}</span>
            <span>{t("modelSources.models.upstreamModel")}</span>
            <span>{t("modelSources.models.contextWindow")}</span>
            <span>{t("modelSources.capabilities.reasoning")}</span>
            <span className="leading-tight">{t("modelSources.models.subagents")}</span>
            <span className="leading-tight">{t("modelSources.models.fastMode")}</span>
            <span />
          </div>
          <div className="max-h-[min(50dvh,28rem)] divide-y overflow-y-auto">
            {visibleRows.map(({ field, index }) => {
              const rowLabel = rows[index]?.model.trim() || `#${index + 1}`;
              return (
                <div key={field.id} className={`${ROW_GRID} items-start px-2 py-1.5`}>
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
                    name={`models.${index}.contextWindow`}
                    render={({ field: contextField }) => (
                      <FormItem className="gap-1">
                        <FormControl>
                          <Input
                            {...contextField}
                            aria-label={t("modelSources.models.contextWindowAria", { model: rowLabel })}
                            placeholder={t("modelSources.models.contextWindowPlaceholder")}
                            inputMode="numeric"
                            autoComplete="off"
                            className="px-1"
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
                      <ReasoningCell
                        model={rowLabel}
                        value={reasoningField.value}
                        onChange={reasoningField.onChange}
                      />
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
              );
            })}
            {visibleRows.length === 0 ? (
              <p className="px-2 py-3 text-xs text-muted-foreground">{t("modelSources.models.noMatches")}</p>
            ) : null}
          </div>
        </div>
      </div>
      {listError ? <p className="text-sm text-destructive">{listError}</p> : null}
      {hasBlankContextWindow ? (
        <p className="text-xs text-amber-700 dark:text-amber-300">
          {t("modelSources.fields.contextWindowDefault", { tokens: formatNumber(DEFAULT_SOURCE_CONTEXT_WINDOW) })}
        </p>
      ) : null}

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

type ReasoningCellProps = {
  model: string;
  value: RowReasoning;
  onChange: (value: RowReasoning) => void;
};

// Summarizes the row's reasoning on one line; the controls open over the list.
function ReasoningCell({ model, value, onChange }: ReasoningCellProps) {
  const { t } = useTranslation();
  const isOn = value.state === "on";
  const efforts = isOn ? parseReasoningEffortsInput(value.effortsInput) : [];
  const defaultEffort = findReasoningEffort(efforts, value.defaultEffort);
  const label = defaultEffort ?? t(REASONING_STATES[value.state]);
  const count = efforts.length > 0 ? `· ${efforts.length}` : "";

  return (
    // Modal, so the popover scrolls inside the dialog and returns focus here.
    <Popover modal>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="outline"
          className="w-full gap-1 px-2 text-xs"
          title={efforts.join(", ") || undefined}
          aria-label={t("modelSources.models.reasoningEditAria", { model, summary: `${label} ${count}`.trim() })}
        >
          <span className="truncate">{label}</span>
          {count ? <span className="shrink-0 text-muted-foreground">{count}</span> : null}
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        collisionPadding={16}
        aria-label={t("modelSources.models.reasoningAria", { model })}
        className="grid max-h-(--radix-popover-content-available-height) w-md max-w-[calc(100vw-2rem)] grid-cols-[auto_minmax(0,1fr)] items-center gap-3 overflow-y-auto text-sm"
      >
        <span>{t("modelSources.capabilities.reasoning")}</span>
        <Select
          value={value.state}
          onValueChange={(state: RowReasoning["state"]) =>
            onChange(
              state === "on" && !parseReasoningEffortsInput(value.effortsInput).length
                ? { state, effortsInput: "low, medium, high", defaultEffort: "medium" }
                : { ...value, state },
            )
          }
        >
          <SelectTrigger className="w-full" aria-label={t("modelSources.models.reasoningAria", { model })}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(REASONING_STATES).map(([state, labelKey]) => (
              <SelectItem key={state} value={state}>
                {t(labelKey)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {isOn ? (
          <>
            <span>{t("modelSources.models.efforts")}</span>
            <Input
              aria-label={t("modelSources.models.effortsAria", { model })}
              value={value.effortsInput}
              onChange={(event) => onChange({ ...value, effortsInput: event.target.value })}
              placeholder={t("modelSources.fields.reasoningEffortsPlaceholder")}
              autoComplete="off"
            />
            <span>{t("modelSources.models.defaultEffort")}</span>
            <Select
              value={defaultEffort ?? ""}
              onValueChange={(effort) => {
                // Radix reports "" by itself when the list changes; that is not a choice.
                if (effort) onChange({ ...value, defaultEffort: effort });
              }}
              disabled={efforts.length === 0}
            >
              <SelectTrigger className="w-full" aria-label={t("modelSources.models.defaultEffortAria", { model })}>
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
      </PopoverContent>
    </Popover>
  );
}
