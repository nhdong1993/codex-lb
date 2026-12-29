import { useId } from "react";
import { useTranslation } from "react-i18next";

import { Checkbox } from "@/components/ui/checkbox";
import { ModelMultiSelect } from "@/features/api-keys/components/model-multi-select";

export type ImageModelPolicyFieldProps = {
  /** `null` allows every image model, `[]` turns the Images API off. */
  value: string[] | null;
  onChange: (value: string[] | null) => void;
};

export function ImageModelPolicyField({ value, onChange }: ImageModelPolicyFieldProps) {
  const { t } = useTranslation();
  const offId = useId();
  const off = value?.length === 0;

  return (
    <div className="space-y-1">
      <div className="text-sm font-medium">{t("apiKeys.form.allowedImageModels")}</div>
      <ModelMultiSelect
        kind="image"
        value={value ?? []}
        onChange={(models) => onChange(models.length > 0 ? models : null)}
        placeholder={off ? t("apiKeys.imageModels.off") : undefined}
        disabled={off}
      />
      <div className="flex items-center gap-2 rounded-md border p-2 text-sm">
        <Checkbox id={offId} checked={off} onCheckedChange={(checked) => onChange(checked === true ? [] : null)} />
        <label htmlFor={offId} className="cursor-pointer">
          {t("apiKeys.form.turnImagesOff")}
        </label>
      </div>
    </div>
  );
}
