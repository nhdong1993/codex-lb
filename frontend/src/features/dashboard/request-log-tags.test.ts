import { describe, expect, it } from "vitest";

import { CLIENT_APP_COLORS, clientAppTag } from "@/features/dashboard/request-log-tags";

const other = clientAppTag("other");

describe("clientAppTag", () => {
  it("shows an operator's label and color", () => {
    const tag = clientAppTag("custom:emerald:Studio: β");

    expect(tag.label).toBe("Studio: β");
    expect(tag.labelKey).toBeUndefined();
    expect(tag.className).toBe(clientAppTag("codex_app").className);
  });

  it.each(["custom:emerald:", "custom:emerald", "custom::X", "custom:#ff0000:X", "custom:constructor:X", "constructor", "new_code"])(
    "shows %s as Other",
    (code) => {
      expect(clientAppTag(code)).toEqual(other);
    },
  );

  it("gives every selectable color its own light and dark classes", () => {
    const classes = CLIENT_APP_COLORS.map((color) => clientAppTag(`custom:${color}:X`).className);

    expect(classes).not.toContain(other.className);
    expect(new Set(classes).size).toBe(CLIENT_APP_COLORS.length);
    for (const className of classes) {
      expect(className).toMatch(/^bg-\S+ text-\S+ dark:text-\S+$/);
    }
  });
});
