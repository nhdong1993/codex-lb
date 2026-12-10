export const SETTINGS_SECTION_IDS = [
  "general",
  "access",
  "api-keys",
  "routing",
  "reliability",
  "network",
  "models",
  "quota-planner",
  "sessions",
  "data",
] as const;

export type SettingsSectionId = (typeof SETTINGS_SECTION_IDS)[number];

const FIREWALL_HASH = "#firewall";

/** The id of the card a Settings hash points at. */
export function settingsCardAnchorId(hash: string): string | undefined {
  return hash === FIREWALL_HASH ? hash.slice(1) : undefined;
}

/**
 * The section a Settings URL opens. A recognised hash names a card, so it wins
 * over `?section=`; `?advanced=1` is the old link to the expanded Advanced group.
 */
export function resolveSettingsSection(search: string, hash: string): SettingsSectionId {
  if (hash === FIREWALL_HASH) {
    return "network";
  }
  const params = new URLSearchParams(search);
  const requested = SETTINGS_SECTION_IDS.find((id) => id === params.get("section"));
  return requested ?? (params.get("advanced") === "1" ? "routing" : "general");
}
