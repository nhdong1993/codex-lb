import { afterEach, describe, expect, it, vi } from "vitest";

import i18n, { KEY_DASHBOARD_LANGUAGE_STORAGE_KEY, LANGUAGE_STORAGE_KEY, normalizeSupportedLanguage } from "@/i18n";
import en from "@/i18n/locales/en.json";
import ko from "@/i18n/locales/ko.json";
import { KeyDashboardRequestLogSchema } from "@/features/key-dashboard/schemas";
import viLocale from "@/i18n/locales/vi.json";
import zhCN from "@/i18n/locales/zh-CN.json";

describe("locale key parity", () => {
  it.each([
    ["ko", ko],
    ["zh-CN", zhCN],
  ])("%s defines exactly the keys that en defines", (_locale, resource) => {
    expect(Object.keys(resource).sort()).toEqual(Object.keys(en).sort());
  });
});

describe("normalizeSupportedLanguage", () => {
  it("keeps exact supported locales", () => {
    expect(normalizeSupportedLanguage("en")).toBe("en");
    expect(normalizeSupportedLanguage("zh-CN")).toBe("zh-CN");
  });

  it("normalizes detected regional locales to supported toggle values", () => {
    expect(normalizeSupportedLanguage("en-US")).toBe("en");
    expect(normalizeSupportedLanguage("zh")).toBe("zh-CN");
    expect(normalizeSupportedLanguage("zh-Hans-CN")).toBe("zh-CN");
    expect(normalizeSupportedLanguage("ZH-cn")).toBe("zh-CN");
  });

  it("falls back to English for missing or unsupported locales", () => {
    expect(normalizeSupportedLanguage(undefined)).toBe("en");
    expect(normalizeSupportedLanguage("fr-FR")).toBe("en");
  });

  it("keeps normalized Chinese detections on the supported zh-CN resource", async () => {
    await i18n.changeLanguage(normalizeSupportedLanguage("zh"));

    expect(i18n.resolvedLanguage).toBe("zh-CN");
  });
});

describe("key dashboard language", () => {
  const PAGE_KEYS = /^(keyDashboard\.|dashboard\.(requests|requestDetails|requestStatus|requestKind|pagination)\.|components\.copyButton\.|formatters\.|common\.(units\.(cached|cachedShort|input|output)$|(notifications|loading|cancel|confirm|actions\.close)$))/;

  afterEach(() => {
    window.localStorage.removeItem(KEY_DASHBOARD_LANGUAGE_STORAGE_KEY);
    window.localStorage.removeItem(LANGUAGE_STORAGE_KEY);
    vi.restoreAllMocks();
  });

  async function load(url: string, browser: string) {
    window.history.replaceState({}, "", url);
    vi.spyOn(window.navigator, "languages", "get").mockReturnValue([browser]);
    vi.spyOn(window.navigator, "language", "get").mockReturnValue(browser);
    vi.resetModules();
    return (await import("@/i18n")).default;
  }

  it("translates every string the page can show", () => {
    expect(Object.keys(en).filter((key) => PAGE_KEYS.test(key) && !(key in viLocale))).toEqual([]);
    expect(Object.keys(viLocale).filter((key) => !(key in en))).toEqual([]);
    for (const kind of KeyDashboardRequestLogSchema.shape.requestKind.options) {
      expect(viLocale).toHaveProperty([`dashboard.requestKind.${kind}`]);
    }
    const placeholders = (text: string) => (text.match(/{{\w+}}/g) ?? []).sort();
    for (const [key, text] of Object.entries(viLocale)) {
      expect(placeholders(text), key).toEqual(placeholders(en[key as keyof typeof en]));
    }
  });

  it.each([
    ["/key-dashboard", "vi", "vi"],
    ["/key-dashboard/", "VI-vn", "vi"],
    ["/KEY-DASHBOARD", "vi-VN", "vi"],
    ["/key-dashboard", "ko-KR", "en"],
    ["/key-dashboard", "viv", "en"],
    ["/key-dashboard-other", "vi-VN", "en"],
    ["/accounts", "vi-VN", "en"],
    ["/accounts", "ko-KR", "ko"],
  ])("opens %s with a %s browser in %s", async (url, browser, expected) => {
    expect((await load(url, browser)).resolvedLanguage).toBe(expected);
    expect(document.documentElement.lang).toBe(expected);
  });

  it("stores the choice apart from the administrator language and ignores the URL", async () => {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, "ko");
    await (await load("/key-dashboard", "vi-VN")).changeLanguage("en");
    expect(window.localStorage.getItem(KEY_DASHBOARD_LANGUAGE_STORAGE_KEY)).toBe("en");
    expect((await load("/key-dashboard?lang=vi", "vi-VN")).resolvedLanguage).toBe("en");
    expect((await load("/accounts", "vi-VN")).resolvedLanguage).toBe("ko");
    expect((await load("/accounts?lang=zh-CN", "vi-VN")).resolvedLanguage).toBe("zh-CN");
  });
});
