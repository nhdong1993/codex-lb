// shortcut: mirrors the backend admission rule in app/core/openai/images.py (the PUT still
// validates); drop it once /api/models flags image models itself.
const IMAGE_MODEL_PATTERN = /^gpt-image-[a-z0-9]+(?:[.-][a-z0-9]+)*$/;
const IMAGE_MODEL_MAX_LENGTH = 64;

/** True when the server would accept `id` as an image model name. */
export function isAdmittedImageModel(id: string): boolean {
  return id.length <= IMAGE_MODEL_MAX_LENGTH && IMAGE_MODEL_PATTERN.test(id);
}
