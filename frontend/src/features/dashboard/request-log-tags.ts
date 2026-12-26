const NEUTRAL_TAG_CLASS = "bg-zinc-500/12 text-zinc-700 dark:text-zinc-300";

/** Colors an operator can choose. Whole class names, so Tailwind finds them. Same names as `ClientAppColor` in the backend. */
const CLIENT_APP_COLOR_CLASSES = {
  red: "bg-red-500/15 text-red-800 dark:text-red-300",
  orange: "bg-orange-500/15 text-orange-800 dark:text-orange-300",
  amber: "bg-amber-500/15 text-amber-800 dark:text-amber-300",
  yellow: "bg-yellow-500/15 text-yellow-800 dark:text-yellow-300",
  lime: "bg-lime-500/15 text-lime-800 dark:text-lime-300",
  green: "bg-green-500/15 text-green-800 dark:text-green-300",
  emerald: "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300",
  teal: "bg-teal-500/15 text-teal-800 dark:text-teal-300",
  cyan: "bg-cyan-500/15 text-cyan-800 dark:text-cyan-300",
  sky: "bg-sky-500/15 text-sky-800 dark:text-sky-300",
  blue: "bg-blue-500/15 text-blue-800 dark:text-blue-300",
  indigo: "bg-indigo-500/15 text-indigo-800 dark:text-indigo-300",
  violet: "bg-violet-500/15 text-violet-800 dark:text-violet-300",
  purple: "bg-purple-500/15 text-purple-800 dark:text-purple-300",
  fuchsia: "bg-fuchsia-500/15 text-fuchsia-800 dark:text-fuchsia-300",
  pink: "bg-pink-500/15 text-pink-800 dark:text-pink-300",
  rose: "bg-rose-500/15 text-rose-800 dark:text-rose-300",
  slate: "bg-slate-500/20 text-slate-800 dark:text-slate-200",
};

export type ClientAppColor = keyof typeof CLIENT_APP_COLOR_CLASSES;
export const CLIENT_APP_COLORS = Object.keys(CLIENT_APP_COLOR_CLASSES) as [ClientAppColor, ...ClientAppColor[]];

/** `labelKey` is set when the label is a description to translate, not a product name. */
type RequestLogTag = { label: string; labelKey?: string; className: string };

/** Keys are the built-in `clientApp` codes returned by the request-log APIs. */
const CLIENT_APP_TAGS: Record<string, RequestLogTag> = {
  codex_app: { label: "Codex App", className: CLIENT_APP_COLOR_CLASSES.emerald },
  codex_mobile: { label: "Codex Mobile", className: CLIENT_APP_COLOR_CLASSES.teal },
  codex_tui: { label: "Codex TUI", className: CLIENT_APP_COLOR_CLASSES.violet },
  codex_cli: { label: "Codex CLI", className: CLIENT_APP_COLOR_CLASSES.indigo },
  codex_exec: { label: "Codex Exec", className: CLIENT_APP_COLOR_CLASSES.rose },
  codex_vscode: { label: "Codex VS Code", className: CLIENT_APP_COLOR_CLASSES.blue },
  codex_antigravity: { label: "Codex Antigravity", className: CLIENT_APP_COLOR_CLASSES.fuchsia },
  orca: { label: "Orca", className: CLIENT_APP_COLOR_CLASSES.cyan },
  pi: { label: "Pi", className: CLIENT_APP_COLOR_CLASSES.pink },
  pi_windows: { label: "Pi Windows", className: CLIENT_APP_COLOR_CLASSES.pink },
  pi_macos: { label: "Pi macOS", className: CLIENT_APP_COLOR_CLASSES.pink },
  pi_linux: { label: "Pi Linux", className: CLIENT_APP_COLOR_CLASSES.pink },
  claude_code: { label: "Claude Code", className: CLIENT_APP_COLOR_CLASSES.orange },
  opencode: { label: "OpenCode", className: CLIENT_APP_COLOR_CLASSES.lime },
  browser: { label: "Browser", labelKey: "dashboard.requests.clientApp.browser", className: CLIENT_APP_COLOR_CLASSES.yellow },
  api_client: { label: "API client", labelKey: "dashboard.requests.clientApp.api_client", className: CLIENT_APP_COLOR_CLASSES.slate },
  other: { label: "Other", labelKey: "dashboard.requests.clientApp.other", className: NEUTRAL_TAG_CLASS },
};

// hole-d's effort palette. Low, medium, xhigh and ultra are slightly darker on
// light surfaces, where the originals fall below a 4.5:1 text contrast. A Map,
// because model sources define their own effort names, even "constructor".
const EFFORT_TAG_CLASSES = new Map([
  ["low", "bg-[#136c35]/12 text-[#136c35] dark:bg-[#6bda93]/12 dark:text-[#6bda93]"],
  ["medium", "bg-[#005bb5]/12 text-[#005bb5] dark:bg-[#70b7ff]/12 dark:text-[#70b7ff]"],
  ["high", "bg-[#7e22ce]/12 text-[#7e22ce] dark:bg-[#cf9aff]/12 dark:text-[#cf9aff]"],
  ["xhigh", "bg-[#a24a08]/12 text-[#a24a08] dark:bg-[#ffbd70]/12 dark:text-[#ffbd70]"],
  ["max", "bg-[#be185d]/12 text-[#be185d] dark:bg-[#ff8faa]/12 dark:text-[#ff8faa]"],
  ["ultra", "bg-[#915806]/12 text-[#915806] dark:bg-[#ffe276]/12 dark:text-[#ffe276]"],
]);

export function clientAppTag(clientApp: string): RequestLogTag {
  // An operator's own tag arrives as `custom:<color>:<label>`.
  const [, color, label] = /^custom:([a-z]+):(.+)$/.exec(clientApp) ?? [];
  if (label && Object.hasOwn(CLIENT_APP_COLOR_CLASSES, color)) {
    return { label, className: CLIENT_APP_COLOR_CLASSES[color as ClientAppColor] };
  }
  return Object.hasOwn(CLIENT_APP_TAGS, clientApp) ? CLIENT_APP_TAGS[clientApp] : CLIENT_APP_TAGS.other;
}

export function effortTag(effort: string): RequestLogTag {
  const key = effort.trim().toLowerCase();
  // Codex keeps "persistent" in local settings and sends it to the API as "disabled".
  if (key === "persistent" || key === "disabled") {
    return { label: "persistent", className: "effort-persistent" };
  }
  return { label: effort, className: EFFORT_TAG_CLASSES.get(key) ?? NEUTRAL_TAG_CLASS };
}
