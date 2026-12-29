import { ImageIcon } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useModels } from "@/features/api-keys/hooks/use-models";
import { InheritBadge } from "@/features/settings/components/inherit-badge";
import { isAdmittedImageModel } from "@/features/settings/image-models";
import { buildSettingsUpdateRequest } from "@/features/settings/payload";
import type { DashboardSettings, SettingsUpdateRequest } from "@/features/settings/schemas";

const SUGGESTIONS_ID = "image-default-model-suggestions";

export type ImageDefaultModelSettingsProps = {
  settings: DashboardSettings;
  busy: boolean;
  onSave: (payload: SettingsUpdateRequest) => Promise<void>;
};

/**
 * Public image model used when an Images request omits `model`. Inherits
 * CODEX_LB_IMAGES_DEFAULT_MODEL (or gpt-image-2) until saved here; an empty
 * field returns to the inherited value.
 */
export function ImageDefaultModelSettings({ settings, busy, onSave }: ImageDefaultModelSettingsProps) {
  const { t } = useTranslation();
  const models = useModels();
  const owned = settings.provenance?.images_default_model?.source === "dashboard";
  const saved = owned ? (settings.imagesDefaultModel ?? "") : "";
  const [form, setForm] = useState({ saved, draft: saved });
  if (form.saved !== saved) {
    // Reseed only a clean field: a conflict refetch must not overwrite what was typed.
    setForm({ saved, draft: form.draft === form.saved ? saved : form.draft });
  }

  if (settings.imagesDefaultModel === undefined) {
    return null; // The backend predates the setting.
  }
  // The settings mutation owns the error toast and refetch; keep the draft on failure.
  const save = async (payload: SettingsUpdateRequest) => {
    try {
      await onSave(payload);
    } catch {
      return; // Handled by the mutation.
    }
    // The sent value is now saved and clean, so a newer refetched value (another writer) replaces it.
    const sent = payload.imagesDefaultModel ?? "";
    setForm({ saved: sent, draft: sent });
  };
  const value = form.draft.trim();
  const suggestions = (models.data ?? []).map((model) => model.id).filter(isAdmittedImageModel);

  return (
    <section className="rounded-xl border bg-card p-5">
      <div className="flex items-center gap-2.5">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10">
          <ImageIcon className="h-4 w-4 text-primary" aria-hidden="true" />
        </div>
        <div className="min-w-0">
          <h3 className="text-sm font-semibold">{t("settings.imageDefaultModel.title")}</h3>
          <p className="text-xs text-muted-foreground">{t("settings.imageDefaultModel.description")}</p>
        </div>
      </div>
      <form
        className="mt-3 flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void save(buildSettingsUpdateRequest(settings, { imagesDefaultModel: value === "" ? null : value }));
        }}
      >
        <Input
          aria-label={t("settings.imageDefaultModel.label")}
          className="h-8 min-w-0 flex-1 basis-56 font-mono text-xs"
          list={SUGGESTIONS_ID}
          placeholder={settings.imagesDefaultModel}
          value={form.draft}
          disabled={busy}
          onChange={(event) => setForm((current) => ({ ...current, draft: event.target.value }))}
        />
        <datalist id={SUGGESTIONS_ID}>
          {suggestions.map((id) => (
            <option key={id} value={id} />
          ))}
        </datalist>
        <Button type="submit" size="sm" className="h-8" disabled={busy}>
          {t("settings.imageDefaultModel.save")}
        </Button>
        <InheritBadge
          settings={settings}
          name="images_default_model"
          field="imagesDefaultModel"
          busy={busy}
          onSave={save}
        />
      </form>
      <p className="mt-2 text-[11px] text-muted-foreground">{t("settings.imageDefaultModel.note")}</p>
    </section>
  );
}
