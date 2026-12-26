import { useRef, useState, type FormEvent } from "react";
import { Pencil, Plus, Tags, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PaginationControls } from "@/features/dashboard/components/filters/pagination-controls";
import { CLIENT_APP_COLORS, clientAppTag, type ClientAppColor } from "@/features/dashboard/request-log-tags";
import type { ClientAppTag } from "@/features/settings/schemas";
import { useDialogState } from "@/hooks/use-dialog-state";
import { usePagedRows } from "@/hooks/use-paged-rows";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

const colorClass = (color: ClientAppColor) => clientAppTag(`custom:${color}:x`).className;

function TagBadge({ label, color }: Pick<ClientAppTag, "label" | "color">) {
  return (
    <Badge
      variant="outline"
      data-testid="client-app-tag-preview"
      title={label}
      className={cn("max-w-full border-transparent", colorClass(color))}
    >
      <span className="truncate">{label}</span>
    </Badge>
  );
}

type TagFormProps = {
  tags: ClientAppTag[];
  /** The tag being edited, or null for a new one. */
  editing: ClientAppTag | null;
  busy: boolean;
  onSave: (tags: ClientAppTag[]) => Promise<void>;
  onClose: () => void;
};

function TagForm({ tags, editing, busy, onSave, onClose }: TagFormProps) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState<ClientAppTag>(editing ?? { match: "", label: "", color: "sky" });
  const [error, setError] = useState<string | null>(null);
  const [labelError, setLabelError] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const next = { ...draft, match: draft.match.trim(), label: draft.label.trim() };
    // Same rule as the server: characters, not UTF-16 units, on one line.
    if (!/^[^\p{Cc}\p{Zl}\p{Zp}]{1,32}$/u.test(next.label)) {
      setLabelError(true);
      return;
    }
    // The list may have been reloaded since this dialog opened.
    const index = tags.findIndex((tag) => tag.match === editing?.match);
    if (editing && (tags[index]?.label !== editing.label || tags[index].color !== editing.color)) {
      setError(t("settings.clientApps.dialog.changed"));
      return;
    }
    if (tags.some((tag, other) => other !== index && tag.match === next.match.toLowerCase())) {
      setError(t("settings.clientApps.dialog.duplicate"));
      return;
    }
    try {
      await onSave(index < 0 ? [...tags, next] : tags.with(index, next));
      onClose();
    } catch (cause) {
      // The settings mutation already shows a toast; keep the draft.
      if (cause instanceof ApiError && cause.status === 422) {
        setError(t("settings.clientApps.dialog.rejected"));
      }
    }
  };

  return (
    <form className="space-y-4" onSubmit={(event) => void submit(event)}>
      <div className="space-y-1.5">
        <Label htmlFor="client-app-match">{t("settings.clientApps.dialog.match")}</Label>
        <Input
          id="client-app-match"
          autoComplete="off"
          required
          value={draft.match}
          aria-invalid={error !== null}
          aria-describedby="client-app-match-hint"
          onChange={(event) => {
            setDraft({ ...draft, match: event.target.value });
            setError(null);
          }}
        />
        <p id="client-app-match-hint" className="text-xs text-muted-foreground">
          {t("settings.clientApps.dialog.matchHint")}
        </p>
        {error ? (
          <p role="alert" className="text-xs text-destructive">
            {error}
          </p>
        ) : null}
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="client-app-label">{t("settings.clientApps.dialog.label")}</Label>
        <Input
          id="client-app-label"
          autoComplete="off"
          required
          value={draft.label}
          aria-invalid={labelError}
          onChange={(event) => {
            setDraft({ ...draft, label: event.target.value });
            setLabelError(false);
          }}
        />
        {labelError ? (
          <p role="alert" className="text-xs text-destructive">
            {t("settings.clientApps.dialog.labelInvalid")}
          </p>
        ) : null}
      </div>
      <fieldset>
        <legend className="mb-1.5 text-sm font-medium">{t("settings.clientApps.dialog.color")}</legend>
        <div className="flex flex-wrap gap-1.5">
          {CLIENT_APP_COLORS.map((color) => (
            <label
              key={color}
              className={cn(
                "cursor-pointer rounded-full px-2 py-0.5 text-xs font-medium has-checked:ring-2 has-checked:ring-ring has-focus-visible:outline-2 has-focus-visible:outline-offset-2",
                colorClass(color),
              )}
            >
              <input
                type="radio"
                name="client-app-color"
                className="sr-only"
                checked={draft.color === color}
                onChange={() => setDraft({ ...draft, color })}
              />
              {color}
            </label>
          ))}
        </div>
      </fieldset>
      <DialogFooter className="flex-col sm:items-center sm:justify-between">
        <span className="flex min-w-0 max-w-full items-center gap-2 text-xs text-muted-foreground">
          {t("settings.clientApps.dialog.preview")}
          <TagBadge label={draft.label.trim() || "…"} color={draft.color} />
        </span>
        <Button type="submit" disabled={busy}>
          {t("common.actions.save")}
        </Button>
      </DialogFooter>
    </form>
  );
}

export type ClientAppTagSettingsProps = {
  tags: ClientAppTag[];
  busy: boolean;
  onSave: (tags: ClientAppTag[]) => Promise<void>;
};

export function ClientAppTagSettings({ tags, busy, onSave }: ClientAppTagSettingsProps) {
  const { t } = useTranslation();
  // The dialog has no trigger element to give focus back to, so remember the button that opened it.
  const [form, setForm] = useState<{ open: boolean; tag: ClientAppTag | null; opener: HTMLElement | null }>({
    open: false,
    tag: null,
    opener: null,
  });
  const openForm = (opener: HTMLElement, tag: ClientAppTag | null) => setForm({ open: true, tag, opener });
  const addButtonRef = useRef<HTMLButtonElement>(null);
  const closeForm = () => setForm((current) => ({ ...current, open: false }));
  const removeDialog = useDialogState<ClientAppTag>();
  const paged = usePagedRows(tags);

  return (
    <section className="space-y-3 rounded-xl border bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10">
            <Tags className="h-4 w-4 text-primary" aria-hidden="true" />
          </div>
          <div>
            <h3 className="text-sm font-semibold">{t("settings.clientApps.title")}</h3>
            <p className="text-xs text-muted-foreground">{t("settings.clientApps.description")}</p>
          </div>
        </div>
        <Button ref={addButtonRef} type="button" size="sm" variant="outline" disabled={busy} onClick={(event) => openForm(event.currentTarget, null)}>
          <Plus aria-hidden="true" />
          {t("settings.clientApps.add")}
        </Button>
      </div>

      {tags.length === 0 ? (
        <p className="text-xs text-muted-foreground">{t("settings.clientApps.empty")}</p>
      ) : (
        <div className="overflow-hidden rounded-lg border">
          <Table containerClassName="scroll-frame" className="table-fixed">
            <TableHeader>
              <TableRow>
                <TableHead>{t("settings.clientApps.columns.tag")}</TableHead>
                <TableHead>{t("settings.clientApps.columns.match")}</TableHead>
                <TableHead className="w-24 text-right">{t("apiKeys.table.actions")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {paged.rows.map((tag) => (
                <TableRow key={tag.match}>
                  <TableCell className="py-1.5">
                    <TagBadge label={tag.label} color={tag.color} />
                  </TableCell>
                  <TableCell className="truncate py-1.5 font-mono text-xs" title={tag.match}>
                    {tag.match}
                  </TableCell>
                  <TableCell className="py-1.5 text-right">
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      disabled={busy}
                      aria-label={t("settings.clientApps.editAria", { label: tag.label })}
                      onClick={(event) => openForm(event.currentTarget, tag)}
                    >
                      <Pencil aria-hidden="true" />
                    </Button>
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      className="text-destructive hover:text-destructive"
                      disabled={busy}
                      aria-label={t("settings.clientApps.removeAria", { label: tag.label })}
                      onClick={() => removeDialog.show(tag)}
                    >
                      <Trash2 aria-hidden="true" />
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {paged.pagination ? <PaginationControls {...paged.pagination} /> : null}

      <Dialog open={form.open} onOpenChange={closeForm}>
        <DialogContent
          className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-md"
          // Renaming an app replaces its row, and the button in it.
          onCloseAutoFocus={() => (form.opener?.isConnected ? form.opener : addButtonRef.current)?.focus()}
        >
          <DialogHeader>
            <DialogTitle>
              {t(form.tag ? "settings.clientApps.dialog.editTitle" : "settings.clientApps.dialog.addTitle")}
            </DialogTitle>
            <DialogDescription>{t("settings.clientApps.dialog.description")}</DialogDescription>
          </DialogHeader>
          <TagForm tags={tags} editing={form.tag} busy={busy} onSave={onSave} onClose={closeForm} />
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={removeDialog.open}
        title={t("settings.clientApps.removeDialog.title")}
        description={t("settings.clientApps.removeDialog.description", { match: removeDialog.data?.match ?? "" })}
        confirmLabel={t("common.actions.remove")}
        onOpenChange={removeDialog.onOpenChange}
        onConfirm={() => {
          // The settings mutation owns the error toast.
          void onSave(tags.filter((tag) => tag.match !== removeDialog.data?.match)).catch(() => undefined);
          removeDialog.hide();
        }}
      />
    </section>
  );
}
