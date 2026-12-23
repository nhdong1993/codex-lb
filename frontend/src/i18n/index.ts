import i18n from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";
import { matchRoutes } from "react-router-dom";

import en from "./locales/en.json";
import ko from "./locales/ko.json";
import vi from "./locales/vi.json";
import zhCN from "./locales/zh-CN.json";

export const SUPPORTED_LANGUAGES = ["en", "zh-CN", "ko"] as const;
export type SupportedLanguage = (typeof SUPPORTED_LANGUAGES)[number];

export const LANGUAGE_STORAGE_KEY = "codex-lb-language";
export const KEY_DASHBOARD_LANGUAGE_STORAGE_KEY = "codex-lb-key-dashboard-language";

const resources = {
  en: { translation: en },
  "zh-CN": { translation: zhCN },
  ko: { translation: ko },
  // Only the strings of /key-dashboard, so the administrator dashboard never offers it.
  vi: { translation: vi },
} as const;

export function normalizeSupportedLanguage(lng: string | null | undefined): SupportedLanguage {
  if (!lng) {
    return "en";
  }
  const exactMatch = SUPPORTED_LANGUAGES.find((supported) => supported.toLowerCase() === lng.toLowerCase());
  if (exactMatch) {
    return exactMatch;
  }
  const baseLanguage = lng.split(/[-_]/, 1)[0]?.toLowerCase();
  if (baseLanguage === "zh") {
    return "zh-CN";
  }
  if (baseLanguage === "en") {
    return "en";
  }
  if (baseLanguage === "ko") {
    return "ko";
  }
  return "en";
}

function normalizeKeyDashboardLanguage(lng: string): "en" | "vi" {
  return lng.split(/[-_]/, 1)[0].toLowerCase() === "vi" ? "vi" : "en";
}

// /key-dashboard speaks Vietnamese or English and keeps its own choice. It is always a full page load.
const onKeyDashboard = typeof window !== "undefined"
  && matchRoutes([{ path: "/key-dashboard" }], window.location) !== null;

void i18n
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources,
    supportedLngs: [...SUPPORTED_LANGUAGES, "vi"],
    fallbackLng: "en",
    load: "currentOnly",
    interpolation: { escapeValue: false },
    detection: {
      order: onKeyDashboard ? ["localStorage", "navigator"] : ["querystring", "localStorage", "navigator"],
      lookupQuerystring: "lang",
      lookupLocalStorage: onKeyDashboard ? KEY_DASHBOARD_LANGUAGE_STORAGE_KEY : LANGUAGE_STORAGE_KEY,
      caches: ["localStorage"],
      convertDetectedLanguage: onKeyDashboard ? normalizeKeyDashboardLanguage : normalizeSupportedLanguage,
    },
    returnNull: false,
  });

function applyHtmlLang(lng: string): void {
  if (typeof document === "undefined") {
    return;
  }
  document.documentElement.lang = lng;
}

applyHtmlLang(i18n.resolvedLanguage ?? "en");
i18n.on("languageChanged", () => applyHtmlLang(i18n.resolvedLanguage ?? "en"));

export default i18n;
