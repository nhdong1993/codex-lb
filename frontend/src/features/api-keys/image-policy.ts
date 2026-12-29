import type { useTranslation } from "react-i18next";

import { isAdmittedImageModel } from "@/features/settings/image-models";

type Translate = ReturnType<typeof useTranslation>["t"];
type ImagePolicy = { allowedImageModels?: string[] | null };

/** The request carried an image policy but the replica that answered predates it (HA rollout). */
export function imagePolicyIgnored(request: ImagePolicy, response: ImagePolicy): boolean {
  return request.allowedImageModels !== undefined && response.allowedImageModels === undefined;
}

type ModelPolicies = {
  /** `null` is every model and `[]` none, for both kinds. */
  regularModels: string[] | null;
  imageModels: string[] | null;
};

/** Split a key's lists by kind. Shops write `allowedModels` directly, so names may repeat. */
export function modelPolicies(key: ImagePolicy & { allowedModels: string[] | null }): ModelPolicies {
  const names = [...new Set(key.allowedModels ?? [])];
  const named = names.filter(isAdmittedImageModel);
  // A replica that predates the image policy omits it; the image names it still mixes in are the policy.
  const imageModels = key.allowedImageModels === undefined ? (named.length > 0 ? named : null) : key.allowedImageModels;
  return {
    // A list of image names only allows no regular model.
    regularModels: names.length > 0 ? names.filter((name) => !isAdmittedImageModel(name)) : null,
    imageModels: imageModels && [...new Set(imageModels)],
  };
}

export function describeRegularModels(models: string[] | null, t: Translate): string {
  if (!models) return t("apiKeys.modelSelect.all");
  return models.length === 0 ? t("apiKeys.imageModels.noRegular") : models.join(", ");
}

export function describeImageModels(models: string[] | null, t: Translate): string {
  if (!models) return t("apiKeys.imageModels.all");
  return models.length === 0 ? t("apiKeys.imageModels.off") : models.join(", ");
}
