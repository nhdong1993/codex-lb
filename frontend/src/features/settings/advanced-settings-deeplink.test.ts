import { describe, expect, it } from "vitest";

import {
  accessTabFromHash,
  ORGANISATION_SETTINGS_RETURN_URL,
  resolveSettingsSection,
  shouldExpandOrganisationSettings,
} from "@/features/settings/advanced-settings-deeplink";

describe("settings deep links", () => {
  it.each([
    ["", "", "general"],
    ["?section=routing", "", "routing"],
    ["?section=nope", "", "general"],
    ["?section=constructor", "", "general"],
    ["?advanced=1", "", "routing"],
    ["?advanced=1&section=data", "", "data"],
    ["?advanced=1", "#firewall", "network"],
    ["", "#firewall", "network"],
    ["?advanced=1", "#model-catalogue", "models"],
    ["", "#access", "access"],
    ["", "#access-people", "access"],
    ["", "#totp", "access"],
    ["?org=1", "", "access"],
    ["?org=1", "#oidc", "access"],
    ["", "#oidc", "access"],
    ["", "#organisation", "access"],
    ["", "#organisation-refused", "access"],
    ["", "#organisation-login-policy", "access"],
    ["", "#organisation-automatic-accounts", "access"],
    ["?section=routing", "#access", "access"],
    ["?section=routing", "#unknown", "routing"],
  ])("resolves /settings%s%s to the %s section", (search, hash, section) => {
    expect(resolveSettingsSection(search, hash)).toBe(section);
  });

  it("expands the Organisation group for its own anchors", () => {
    expect(shouldExpandOrganisationSettings("", "#organisation")).toBe(true);
    expect(shouldExpandOrganisationSettings("", "#organisation-refused")).toBe(true);
    expect(shouldExpandOrganisationSettings("", "#organisation-login-policy")).toBe(true);
    expect(shouldExpandOrganisationSettings("", "#oidc")).toBe(true);
    expect(shouldExpandOrganisationSettings("", "#firewall")).toBe(false);
    expect(shouldExpandOrganisationSettings("", "")).toBe(false);
  });

  it("honours the destination the sign-in flow returns a browser to", () => {
    // The server fixed this URL; the frontend answers to it or the round trip
    // lands on a collapsed group with the wizard shut.
    const [search, hash] = ORGANISATION_SETTINGS_RETURN_URL.split("/settings")[1].split("#");
    expect(shouldExpandOrganisationSettings(search, `#${hash}`)).toBe(true);
    expect(shouldExpandOrganisationSettings("?org=1", "")).toBe(true);
    expect(shouldExpandOrganisationSettings("?org=0", "")).toBe(false);
    expect(shouldExpandOrganisationSettings("?advanced=1", "")).toBe(false);
  });

  it("maps the Access card hashes to tabs", () => {
    expect(accessTabFromHash("#access-people")).toBe("people");
    expect(accessTabFromHash("#access")).toBe("my-sign-in");
    expect(accessTabFromHash("#totp")).toBe("my-sign-in");
    expect(accessTabFromHash("#firewall")).toBeNull();
    expect(accessTabFromHash("")).toBeNull();
  });
});
