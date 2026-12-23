const NEUTRAL_TAG_CLASS = "bg-zinc-500/12 text-zinc-700 dark:text-zinc-300";
const PI_TAG_CLASS = "bg-pink-500/15 text-pink-800 dark:text-pink-300";

/** `labelKey` is set when the label is a description to translate, not a product name. */
type RequestLogTag = { label: string; labelKey?: string; className: string };

/** Keys are the closed `clientApp` codes returned by the request-log APIs. */
const CLIENT_APP_TAGS: Record<string, RequestLogTag> = {
  codex_app: { label: "Codex App", className: "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300" },
  codex_mobile: { label: "Codex Mobile", className: "bg-teal-500/15 text-teal-800 dark:text-teal-300" },
  codex_tui: { label: "Codex TUI", className: "bg-violet-500/15 text-violet-800 dark:text-violet-300" },
  codex_cli: { label: "Codex CLI", className: "bg-indigo-500/15 text-indigo-800 dark:text-indigo-300" },
  codex_exec: { label: "Codex Exec", className: "bg-rose-500/15 text-rose-800 dark:text-rose-300" },
  codex_vscode: { label: "Codex VS Code", className: "bg-blue-500/15 text-blue-800 dark:text-blue-300" },
  codex_antigravity: { label: "Codex Antigravity", className: "bg-fuchsia-500/15 text-fuchsia-800 dark:text-fuchsia-300" },
  orca: { label: "Orca", className: "bg-cyan-500/15 text-cyan-800 dark:text-cyan-300" },
  pi: { label: "Pi", className: PI_TAG_CLASS },
  pi_windows: { label: "Pi Windows", className: PI_TAG_CLASS },
  pi_macos: { label: "Pi macOS", className: PI_TAG_CLASS },
  pi_linux: { label: "Pi Linux", className: PI_TAG_CLASS },
  claude_code: { label: "Claude Code", className: "bg-orange-500/15 text-orange-800 dark:text-orange-300" },
  opencode: { label: "OpenCode", className: "bg-lime-500/15 text-lime-800 dark:text-lime-300" },
  browser: { label: "Browser", labelKey: "dashboard.requests.clientApp.browser", className: "bg-yellow-500/15 text-yellow-800 dark:text-yellow-300" },
  api_client: { label: "API client", labelKey: "dashboard.requests.clientApp.api_client", className: "bg-slate-500/20 text-slate-800 dark:text-slate-200" },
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
  return CLIENT_APP_TAGS[clientApp] ?? CLIENT_APP_TAGS.other;
}

export function effortTag(effort: string): RequestLogTag {
  const key = effort.trim().toLowerCase();
  // Codex keeps "persistent" in local settings and sends it to the API as "disabled".
  if (key === "persistent" || key === "disabled") {
    return { label: "persistent", className: "effort-persistent" };
  }
  return { label: effort, className: EFFORT_TAG_CLASSES.get(key) ?? NEUTRAL_TAG_CLASS };
}
