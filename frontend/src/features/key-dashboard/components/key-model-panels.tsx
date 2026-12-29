import { ImageIcon, MessageSquareText, type LucideIcon } from "lucide-react";
import { useTranslation } from "react-i18next";

import { modelPolicies } from "@/features/api-keys/image-policy";
import type { KeyDashboardProfile } from "@/features/key-dashboard/schemas";
import { isAdmittedImageModel } from "@/features/settings/image-models";

function prefixOf(model: string): string {
  return model.slice(0, model.indexOf("/") + 1);
}

/** One group per `prefix/`, sorted, so names without a prefix come first. */
function groupByPrefix(models: string[]): [string, string[]][] {
  const groups = new Map<string, string[]>();
  for (const model of [...models].sort()) {
    groups.set(prefixOf(model), [...(groups.get(prefixOf(model)) ?? []), model]);
  }
  return [...groups].sort(([a], [b]) => (a < b ? -1 : 1));
}

type ModelPanelProps = {
  icon: LucideIcon;
  title: string;
  /** Shown instead of the names when there is no list to show. */
  notice: string | null;
  models: string[];
};

function ModelPanel({ icon: Icon, title, notice, models }: ModelPanelProps) {
  const { t } = useTranslation();
  return (
    <section className="min-w-0 rounded-lg border p-3" aria-label={title}>
      <div className="flex items-center justify-between gap-3">
        <h3 className="flex items-center gap-2 text-sm font-medium">
          <Icon className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
          {title}
        </h3>
        {notice === null ? (
          <span className="text-xs text-muted-foreground tabular-nums">
            {t("keyDashboard.profile.modelCount", { count: models.length })}
          </span>
        ) : null}
      </div>
      {notice !== null ? (
        <p className="mt-3 rounded-md bg-muted/35 px-3 py-2 text-sm break-words">{notice}</p>
      ) : (
        <div className="mt-3 space-y-1.5">
          {groupByPrefix(models).map(([prefix, names]) => (
            <ul key={prefix} className="flex flex-wrap gap-1.5">
              {names.map((name) => (
                <li key={name} className="rounded-md bg-muted/60 px-2 py-1 font-mono text-xs break-all">
                  <span className="text-muted-foreground">{prefix}</span>
                  {name.slice(prefix.length)}
                </li>
              ))}
            </ul>
          ))}
        </div>
      )}
    </section>
  );
}

export function KeyModelPanels({ profile }: { profile: KeyDashboardProfile }) {
  const { t } = useTranslation();
  const { enforcedModel } = profile;
  const { regularModels, imageModels } = modelPolicies(profile);
  const enforced = enforcedModel ? t("keyDashboard.profile.enforcedValue", { value: enforcedModel }) : null;
  const imageEnforced = enforcedModel !== null && isAdmittedImageModel(enforcedModel);

  let regularNotice: string | null = null;
  // An enforced image model also replaces the model of regular requests, so none of them can work.
  if (imageEnforced) regularNotice = t("keyDashboard.profile.noRegularModels");
  else if (enforced !== null) regularNotice = enforced;
  else if (regularModels === null) regularNotice = t("keyDashboard.profile.allModels");
  else if (regularModels.length === 0) regularNotice = t("keyDashboard.profile.noRegularModels");
  let imageNotice: string | null = null;
  if (imageEnforced) imageNotice = enforced;
  else if (imageModels === null) imageNotice = t("keyDashboard.profile.allImageModels");
  else if (imageModels.length === 0) imageNotice = t("keyDashboard.profile.imagesOff");

  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <ModelPanel
        icon={MessageSquareText}
        title={t("keyDashboard.profile.regularModels")}
        notice={regularNotice}
        models={regularModels ?? []}
      />
      <ModelPanel
        icon={ImageIcon}
        title={t("keyDashboard.profile.imageModels")}
        notice={imageNotice}
        models={imageModels ?? []}
      />
    </div>
  );
}
