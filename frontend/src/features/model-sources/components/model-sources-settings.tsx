import { Database, Eye, Pencil, Plus, Trash2, TriangleAlert } from "lucide-react";
import { useTranslation } from "react-i18next";

import { AlertMessage } from "@/components/alert-message";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PaginationControls } from "@/features/dashboard/components/filters/pagination-controls";
import { ModelSourceCreateDialog } from "@/features/model-sources/components/model-source-create-dialog";
import { ModelSourceEditDialog } from "@/features/model-sources/components/model-source-edit-dialog";
import {
  DEFAULT_SOURCE_CONTEXT_WINDOW,
  modelsMissingContextWindow,
} from "@/features/model-sources/components/model-source-form";
import { useModelSources } from "@/features/model-sources/hooks/use-model-sources";
import type {
  ModelSource,
  ModelSourceCreateRequest,
  ModelSourceUpdateRequest,
} from "@/features/model-sources/schemas";
import { useDialogState } from "@/hooks/use-dialog-state";
import { usePagedRows } from "@/hooks/use-paged-rows";
import { getErrorMessageOrNull } from "@/utils/errors";
import { formatNumber } from "@/utils/formatters";

function modelPriceLabel(source: ModelSource): string | null {
  const priced = source.models.find(
    (model) => model.inputPer1M !== null || model.outputPer1M !== null,
  );
  if (!priced) return null;
  const input = priced.inputPer1M ?? 0;
  const output = priced.outputPer1M ?? 0;
  return `$${input}/$${output} per 1M`;
}

/** Full text in the details dialog; in a table row an icon, so the source stays on one line. */
function MissingContextWindowWarning({ source, compact = false }: { source: ModelSource; compact?: boolean }) {
  const { t } = useTranslation();
  const models = modelsMissingContextWindow(source.models);
  if (models.length === 0) return null;
  const message = t("modelSources.contextWindowMissing", {
    count: models.length,
    models: models.join(", "),
    tokens: formatNumber(DEFAULT_SOURCE_CONTEXT_WINDOW),
  });
  return compact ? (
    <span title={message} className="ml-1.5 inline-block align-middle text-amber-600 dark:text-amber-400">
      <TriangleAlert className="size-3.5" aria-hidden="true" />
      <span className="sr-only">{message}</span>
    </span>
  ) : (
    <AlertMessage variant="warning">{message}</AlertMessage>
  );
}

export type ModelSourcesSettingsProps = {
  disabled?: boolean;
};

function protocolBadges(source: ModelSource) {
  return [
    source.supportsChatCompletions ? "chat" : null,
    source.supportsResponses ? "responses" : null,
    source.supportsAudioTranscriptions ? "audio" : null,
    source.supportsEmbeddings ? "embeddings" : null,
  ].filter((value): value is string => value !== null);
}

/** Read-only, so it stays available to sessions that cannot edit the source. */
function ModelSourceDetails({ source }: { source: ModelSource }) {
  const { t } = useTranslation();
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button type="button" size="icon-sm" variant="ghost">
          <Eye className="size-4" />
          <span className="sr-only">{t("modelSources.actions.viewAria", { name: source.name })}</span>
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="pr-6 wrap-anywhere">{source.name}</DialogTitle>
        </DialogHeader>
        {/* Nothing inside to focus, so the frame itself takes keyboard scrolling. */}
        <div role="region" aria-label={source.name} tabIndex={0} className="scroll-frame space-y-3">
        <DialogDescription className="break-all">{source.baseUrl}</DialogDescription>
        <MissingContextWindowWarning source={source} />
        <ul aria-label={t("modelSources.table.models")} className="divide-y rounded-lg border text-xs">
          {source.models.map((model) => (
            <li key={model.id} className="flex items-center justify-between gap-3 px-3 py-2">
              <span className="min-w-0 break-all font-mono">{model.model}</span>
              {model.isEnabled ? null : <Badge variant="secondary">{t("common.states.disabled")}</Badge>}
            </li>
          ))}
        </ul>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function ModelSourcesSettings({ disabled = false }: ModelSourcesSettingsProps) {
  const { t } = useTranslation();
  const {
    modelSourcesQuery,
    createMutation,
    updateMutation,
    deleteMutation,
  } = useModelSources();
  const createDialog = useDialogState();
  const editDialog = useDialogState<ModelSource>();
  const deleteDialog = useDialogState<ModelSource>();
  const sources = modelSourcesQuery.data?.sources ?? [];
  const paged = usePagedRows(sources);
  const busy =
    disabled ||
    modelSourcesQuery.isFetching ||
    createMutation.isPending ||
    updateMutation.isPending ||
    deleteMutation.isPending;
  const error =
    getErrorMessageOrNull(modelSourcesQuery.error) ||
    getErrorMessageOrNull(createMutation.error) ||
    getErrorMessageOrNull(updateMutation.error) ||
    getErrorMessageOrNull(deleteMutation.error);

  const createSource = async (payload: ModelSourceCreateRequest) => {
    await createMutation.mutateAsync(payload);
  };

  const updateSource = async (sourceId: string, payload: ModelSourceUpdateRequest) => {
    await updateMutation.mutateAsync({ sourceId, payload });
  };

  return (
    <section className="space-y-4 rounded-xl border bg-card p-5">
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10">
            <Database className="h-4 w-4 text-primary" aria-hidden="true" />
          </div>
          <div className="min-w-0 wrap-anywhere">
	            <h3 className="text-sm font-semibold">{t("modelSources.title")}</h3>
	            <p className="text-xs text-muted-foreground">{t("modelSources.description")}</p>
          </div>
        </div>
        <Button
          type="button"
          size="sm"
          className="h-8 gap-1.5 text-xs"
          disabled={busy}
          onClick={() => createDialog.show()}
        >
          <Plus className="h-3.5 w-3.5" />
	          {t("modelSources.actions.addSource")}
        </Button>
      </div>

      {error ? <AlertMessage variant="error">{error}</AlertMessage> : null}

      {sources.length > 0 ? (
        <>
          <div className="overflow-hidden rounded-xl border">
            <Table containerClassName="scroll-frame">
              <TableHeader>
                <TableRow>
                  <TableHead>{t("modelSources.table.name")}</TableHead>
                  <TableHead>{t("modelSources.table.baseUrl")}</TableHead>
                  <TableHead>{t("modelSources.table.protocols")}</TableHead>
                  <TableHead>{t("modelSources.table.models")}</TableHead>
                  <TableHead>{t("modelSources.table.price")}</TableHead>
                  <TableHead>{t("common.states.enabled")}</TableHead>
                  <TableHead className="text-right">{t("apiKeys.table.actions")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {paged.rows.map((source) => (
                  <TableRow key={source.id}>
                    <TableCell className="max-w-48 truncate font-medium" title={source.name}>
                      {source.name}
                    </TableCell>
                    <TableCell className="max-w-56 truncate text-xs text-muted-foreground" title={source.baseUrl}>
                      {source.baseUrl}
                    </TableCell>
                    <TableCell className="space-x-1">
                      {protocolBadges(source).map((protocol) => (
                        <Badge key={protocol} variant="secondary">
                          {protocol}
                        </Badge>
                      ))}
                    </TableCell>
                    <TableCell className="text-xs tabular-nums">
                      {source.models.length}
                      <MissingContextWindowWarning source={source} compact />
                    </TableCell>
                    <TableCell className="text-xs tabular-nums">{modelPriceLabel(source) ?? "—"}</TableCell>
                    <TableCell>
                      <Switch
                        className="align-middle"
                        aria-label={t("modelSources.actions.toggleAria", { name: source.name })}
                        checked={source.isEnabled}
                        disabled={busy}
                        onCheckedChange={(checked) =>
                          void updateMutation.mutateAsync({
                            sourceId: source.id,
                            payload: { isEnabled: checked },
                          })
                        }
                      />
                    </TableCell>
                    <TableCell className="text-right">
                      <ModelSourceDetails source={source} />
                      <Button
                        type="button"
                        size="icon-sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => editDialog.show(source)}
                      >
                        <Pencil className="size-4" />
                        <span className="sr-only">{t("modelSources.actions.editAria", { name: source.name })}</span>
                      </Button>
                      <Button
                        type="button"
                        size="icon-sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => deleteDialog.show(source)}
                      >
                        <Trash2 className="size-4" />
                        <span className="sr-only">{t("modelSources.actions.deleteAria", { name: source.name })}</span>
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          {paged.pagination ? <PaginationControls {...paged.pagination} /> : null}
        </>
      ) : (
        <div className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">{t("modelSources.empty")}</div>
      )}

      <ModelSourceCreateDialog
        open={createDialog.open}
        busy={createMutation.isPending}
        onOpenChange={createDialog.onOpenChange}
        onSubmit={createSource}
      />

      <ModelSourceEditDialog
        open={editDialog.open}
        busy={updateMutation.isPending}
        source={editDialog.data}
        onOpenChange={editDialog.onOpenChange}
        onSubmit={updateSource}
      />

      <ConfirmDialog
        open={deleteDialog.open}
	        title={t("modelSources.deleteDialog.title")}
	        description={t("modelSources.deleteDialog.description")}
	        confirmLabel={t("common.actions.delete")}
        onOpenChange={deleteDialog.onOpenChange}
        onConfirm={() => {
          if (!deleteDialog.data) return;
          void deleteMutation.mutateAsync(deleteDialog.data.id).finally(() => deleteDialog.hide());
        }}
      />
    </section>
  );
}
