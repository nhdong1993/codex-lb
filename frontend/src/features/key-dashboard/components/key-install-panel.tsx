import { Check, Download, FolderSync, Globe2, Info, KeyRound, Minus, Monitor, PanelsTopLeft, ShieldCheck, Square, Terminal, TriangleAlert, X } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { AlertMessage } from "@/components/alert-message";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { CopyButton } from "@/components/copy-button";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { SpinnerBlock } from "@/components/ui/spinner";
import { getInstallScript, type InstallPlatform } from "@/features/key-dashboard/api";
import { detectInstallPlatform, downloadInstallScript, installCommand, uninstallCommand } from "@/features/key-dashboard/install";
import { ApiError } from "@/lib/api-client";

type KeyInstallPanelProps = {
  apiKey: string;
  onUnauthorized: () => void;
};

const PLATFORMS = [
  { value: "macos", label: "macOS", icon: Monitor },
  { value: "linux", label: "Linux", icon: Terminal },
  { value: "windows", label: "Windows", icon: PanelsTopLeft },
] as const;

const TERMINAL_HELP = {
  macos: "keyDashboard.install.terminalMacos",
  linux: "keyDashboard.install.terminalLinux",
  windows: "keyDashboard.install.terminalWindows",
} as const;

const GUIDANCE = [
  { icon: FolderSync, title: "keyDashboard.install.backupTitle", notice: "keyDashboard.install.backupNotice" },
  { icon: Globe2, title: "keyDashboard.install.environmentTitle", notice: "keyDashboard.install.environmentNotice" },
] as const;

const DISCLOSURE_SUMMARY = "cursor-pointer rounded-lg px-4 py-3 text-sm font-semibold transition-colors hover:bg-muted/50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring";

export function KeyInstallPanel({ apiKey, onUnauthorized }: KeyInstallPanelProps) {
  const { t } = useTranslation();
  const [detected] = useState(() => detectInstallPlatform(window.navigator));
  const [platform, setPlatform] = useState<InstallPlatform>(detected ?? "macos");
  const [keepLogin, setKeepLogin] = useState(true);

  return (
    <section className="install-surface overflow-hidden rounded-2xl border bg-card text-card-foreground shadow-md" aria-labelledby="key-install-heading">
      <div className="space-y-4 p-5 sm:p-8">
        <div className="space-y-1.5">
          <h2 id="key-install-heading" className="text-2xl font-semibold tracking-tight">{t("keyDashboard.install.title")}</h2>
          <p className="text-base text-muted-foreground">{t("keyDashboard.install.description")}</p>
          <p className="text-sm text-muted-foreground">{t("keyDashboard.install.worksWith")}</p>
        </div>
        <section aria-labelledby="key-install-prerequisite" className="flex gap-2.5 text-sm leading-relaxed">
          <Info className="mt-1 size-4 shrink-0 text-primary" aria-hidden="true" />
          <div>
            <h3 id="key-install-prerequisite" className="font-semibold">{t("keyDashboard.install.beforeRun")}</h3>
            <p className="max-w-4xl text-muted-foreground">{t("keyDashboard.install.prerequisite")}</p>
          </div>
        </section>
      </div>

      <div className="grid border-t lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="min-w-0 space-y-8 p-5 sm:p-8">
          <fieldset aria-describedby="install-platform-hint">
            <legend className="mb-4 flex items-center gap-3 text-base font-semibold">
              <StepNumber value={1} />
              {t("keyDashboard.install.platform")}
            </legend>
            <div className="grid grid-cols-3 gap-2 sm:gap-3">
              {PLATFORMS.map((item) => (
                <label key={item.value} className="relative min-w-0 cursor-pointer">
                  <input
                    type="radio"
                    name="install-platform"
                    className="peer sr-only"
                    aria-label={item.label}
                    value={item.value}
                    checked={platform === item.value}
                    onChange={() => setPlatform(item.value)}
                  />
                  <span className="flex flex-col items-center gap-2.5 rounded-xl border bg-muted/50 px-1 py-4 text-sm font-semibold text-muted-foreground transition-colors hover:bg-muted hover:text-foreground peer-checked:border-primary peer-checked:bg-primary peer-checked:text-primary-foreground peer-checked:hover:bg-primary peer-checked:hover:text-primary-foreground peer-focus-visible:ring-2 peer-focus-visible:ring-ring peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-card">
                    <item.icon className="size-6 shrink-0" aria-hidden="true" />
                    <span className="max-w-full truncate">{item.label}</span>
                    {platform === item.value ? <Check className="absolute top-2 right-2 size-4 text-primary-foreground" aria-hidden="true" /> : null}
                  </span>
                </label>
              ))}
            </div>
            <p id="install-platform-hint" className="mt-3 text-sm leading-relaxed text-muted-foreground">
              {detected
                ? t("keyDashboard.install.platformDetected", { platform: PLATFORMS.find((item) => item.value === detected)?.label })
                : t("keyDashboard.install.platformUnknown")}
            </p>
          </fieldset>
          <div className="space-y-4">
            <h3 className="flex items-center gap-3 text-base font-semibold">
              <StepNumber value={2} />
              {t("keyDashboard.install.options")}
            </h3>
            <div className="flex items-start gap-3">
              <Checkbox
                id="install-keep-login"
                className="mt-0.5"
                checked={keepLogin}
                aria-describedby="install-keep-login-description"
                onCheckedChange={(checked) => setKeepLogin(checked === true)}
              />
              <div className="space-y-1">
                <label htmlFor="install-keep-login" className="cursor-pointer text-sm font-medium">{t("keyDashboard.install.keepLogin")}</label>
                <p id="install-keep-login-description" className="text-sm leading-relaxed text-muted-foreground">{t("keyDashboard.install.keepLoginDescription")}</p>
              </div>
            </div>
            {keepLogin ? <KeepLoginWarning /> : null}
          </div>
        </div>

        <InstallerActions
          key={`${platform}-${keepLogin}`}
          platform={platform}
          keepLogin={keepLogin}
          apiKey={apiKey}
          onUnauthorized={onUnauthorized}
          restore={<RestoreSetup platform={platform} />}
        />

        <aside className="min-w-0 space-y-5 border-t p-5 sm:p-8 lg:border-l" aria-labelledby="key-install-guidance">
          <h3 id="key-install-guidance" className="text-base font-semibold">{t("keyDashboard.install.notes")}</h3>
          {GUIDANCE.map((item) => (
            <div key={item.title} className="flex gap-3">
              <item.icon className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
              <div className="space-y-1">
                <h4 className="text-sm font-semibold">{t(item.title)}</h4>
                <p className="text-sm leading-relaxed text-muted-foreground">{t(item.notice)}</p>
              </div>
            </div>
          ))}
          <div className="flex gap-3 text-amber-800 dark:text-amber-200">
            <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
            <div className="space-y-1">
              <h4 className="text-sm font-semibold">{t("keyDashboard.install.secretTitle")}</h4>
              <p className="text-sm leading-relaxed">{t("keyDashboard.install.secretNotice")}</p>
            </div>
          </div>
        </aside>
      </div>
    </section>
  );
}

function StepNumber({ value }: { value: number }) {
  return (
    <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-primary/15 text-sm font-semibold text-primary ring-1 ring-primary/50" aria-hidden="true">
      {value}
    </span>
  );
}

function RestoreSetup({ platform }: { platform: InstallPlatform }) {
  const { t } = useTranslation();
  return (
    <details className="min-w-0 rounded-lg border bg-muted/50">
      <summary className={DISCLOSURE_SUMMARY}>{t("keyDashboard.install.uninstallTitle")}</summary>
      <div className="space-y-3 border-t p-4">
        <p className="text-xs leading-relaxed text-muted-foreground">{t("keyDashboard.install.uninstallNotice")}</p>
        <code className="block rounded-lg border bg-muted/30 px-3 py-2.5 text-xs leading-relaxed [overflow-wrap:anywhere]">{uninstallCommand(platform)}</code>
        <CopyButton key={platform} value={uninstallCommand(platform)} label={t("keyDashboard.install.copyUninstall")} />
      </div>
    </details>
  );
}

/** Decoration only: frames the command like the terminal the user is about to open. */
function TerminalTitleBar({ platform, shell }: { platform: InstallPlatform; shell: string }) {
  return (
    <div className="flex h-10 items-center gap-3 bg-white/8 px-4 text-xs font-medium text-slate-300">
      {platform === "macos" ? (
        <span className="flex gap-2" aria-hidden="true">
          <span className="size-3 rounded-full bg-[#ff5f57]" />
          <span className="size-3 rounded-full bg-[#febc2e]" />
          <span className="size-3 rounded-full bg-[#28c840]" />
        </span>
      ) : null}
      {platform === "windows" ? <Terminal className="size-3.5" aria-hidden="true" /> : null}
      <span className={platform === "windows" ? undefined : "mx-auto"}>{shell}</span>
      {platform === "windows" ? (
        <span className="ml-auto flex items-center gap-4" aria-hidden="true">
          <Minus className="size-3.5" />
          <Square className="size-3" />
          <X className="size-3.5" />
        </span>
      ) : null}
      {platform === "linux" ? <span className="rounded-full bg-white/15 p-1" aria-hidden="true"><X className="size-3" /></span> : null}
    </div>
  );
}

function KeepLoginWarning() {
  const { t } = useTranslation();
  return (
    <div role="note" className="rounded-xl border border-orange-400 bg-orange-50 p-4 text-orange-950 dark:border-orange-400/50 dark:bg-[oklch(0.28_0.06_45)] dark:text-orange-100">
      <p className="flex items-center gap-2 text-sm font-bold">
        <TriangleAlert className="size-4 shrink-0" aria-hidden="true" />
        {t("keyDashboard.install.keepLoginWarningTitle")}
      </p>
      <p className="mt-2 text-sm leading-relaxed">{t("keyDashboard.install.keepLoginWarning")}</p>
    </div>
  );
}

type ExportConfirmation = (result: HTMLElement | null | false) => void;

function InstallerActions({
  platform,
  keepLogin,
  apiKey,
  onUnauthorized,
  restore,
}: KeyInstallPanelProps & { platform: InstallPlatform; keepLogin: boolean; restore: ReactNode }) {
  const { t } = useTranslation();
  const [script, setScript] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const pendingConfirmation = useRef<ExportConfirmation | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void getInstallScript(apiKey, platform, keepLogin, controller.signal).then((result) => {
      if (!controller.signal.aborted) setScript(result);
    }).catch((caught: unknown) => {
      if (controller.signal.aborted) return;
      if (caught instanceof ApiError && caught.status === 401) {
        onUnauthorized();
      } else {
        setError(true);
      }
    });
    return () => controller.abort();
  }, [apiKey, platform, keepLogin, onUnauthorized, attempt]);

  const settleConfirmation = (result: HTMLElement | null | false) => {
    pendingConfirmation.current?.(result);
    pendingConfirmation.current = null;
    setConfirming(false);
  };
  // Exports that send the login access token require an explicit, warned confirmation.
  const confirmExport = keepLogin
    ? () => new Promise<HTMLElement | null | false>((resolve) => {
        // A newer export request cancels any still-pending one instead of leaving it unresolved.
        pendingConfirmation.current?.(false);
        pendingConfirmation.current = resolve;
        setConfirming(true);
      })
    : undefined;
  const shell = platform === "windows" ? "PowerShell" : "Bash";
  const filename = `codex-lb-${platform}.${platform === "windows" ? "ps1" : "sh"}`;
  const ready = !error && script !== null;

  let commandBody: ReactNode;
  if (error) {
    commandBody = (
      <div className="space-y-3">
        <AlertMessage variant="error">{t("keyDashboard.install.loadFailed")}</AlertMessage>
        <Button variant="outline" onClick={() => { setError(false); setAttempt(attempt + 1); }}>
          {t("keyDashboard.refresh")}
        </Button>
      </div>
    );
  } else if (script === null) {
    commandBody = <SpinnerBlock />;
  } else {
    commandBody = (
      <>
        <div className="overflow-hidden rounded-xl bg-[var(--terminal)] text-slate-100 shadow-md ring-1 ring-white/10">
          <TerminalTitleBar platform={platform} shell={shell} />
          <pre className="px-4 pt-5 text-[13px] leading-6 whitespace-pre-wrap [overflow-wrap:anywhere] sm:px-5"><code>{installCommand(platform, "YOUR_API_KEY", window.location.origin, keepLogin)}</code></pre>
          <div className="p-4 sm:p-5 [&_button]:h-12 [&_button]:w-full [&_button]:border-transparent [&_button]:bg-[var(--terminal-action)] [&_button]:text-base [&_button]:text-[var(--terminal)] [&_button]:dark:bg-[var(--terminal-action)] [&_button:hover]:bg-[var(--terminal-action)] [&_button:hover]:text-[var(--terminal)] [&_button:hover]:brightness-110 [&_button:hover]:dark:bg-[var(--terminal-action)]">
            <CopyButton value={installCommand(platform, apiKey, window.location.origin, keepLogin)} label={t("keyDashboard.install.copyCommand")} confirm={confirmExport} />
          </div>
        </div>
        <p className="flex items-start gap-2 text-sm leading-relaxed text-muted-foreground">
          <KeyRound className="mt-1 size-3.5 shrink-0 text-primary" aria-hidden="true" />
          {t("keyDashboard.install.maskedNotice")}
        </p>
      </>
    );
  }

  const download = async () => {
    if (script === null) return;
    if (confirmExport && (await confirmExport()) === false) return;
    downloadInstallScript(script, platform);
  };

  return (
    <>
      <div className="min-w-0 space-y-8 border-t bg-muted/30 p-5 sm:p-8 lg:border-t-0 lg:border-l">
        <div className="space-y-4">
          <h3 className="flex items-center gap-3 text-base font-semibold">
            <StepNumber value={3} />
            {t("keyDashboard.install.directCommand")}
          </h3>
          {commandBody}
        </div>
        <div className="grid gap-8 lg:grid-cols-2">
          <div className="space-y-3">
            <h3 className="flex items-center gap-3 text-base font-semibold">
              <StepNumber value={4} />
              {t("keyDashboard.install.terminalTitle")}
            </h3>
            <p className="text-sm leading-relaxed text-muted-foreground">{t(TERMINAL_HELP[platform])}</p>
          </div>
          <div className="space-y-3">
            <h3 className="flex items-center gap-3 text-base font-semibold">
              <StepNumber value={5} />
              {t("keyDashboard.install.restartTitle")}
            </h3>
            <p className="text-sm leading-relaxed text-muted-foreground">{t("keyDashboard.install.restartNotice")}</p>
          </div>
        </div>
      </div>

      <div className="min-w-0 space-y-4 border-t p-5 sm:p-8">
        <h3 className="text-base font-semibold">{t("keyDashboard.install.otherWays")}</h3>
        <div className="space-y-3">
          {ready ? (
            <details className="min-w-0 rounded-lg border bg-muted/50">
              <summary className={DISCLOSURE_SUMMARY}>
                {t("keyDashboard.install.scriptFile")}{" "}
                <span className="font-mono text-xs font-normal text-muted-foreground [overflow-wrap:anywhere]">{filename}</span>
              </summary>
              <div className="space-y-3 border-t p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <CopyButton value={script} label={t("keyDashboard.install.copyScript")} confirm={confirmExport} />
                  <Button variant="outline" size="sm" onClick={() => void download()}>
                    <Download className="size-4" aria-hidden="true" />
                    {t("keyDashboard.install.downloadScript")}
                  </Button>
                </div>
                <p className="text-xs text-muted-foreground">{t("keyDashboard.install.runFile")}</p>
                <code className="block rounded-lg border bg-muted/30 px-3 py-2.5 text-xs leading-relaxed [overflow-wrap:anywhere]">
                  {platform === "windows" ? "powershell -ExecutionPolicy Bypass -File .\\codex-lb-windows.ps1" : `bash ${filename}`}
                </code>
                <details className="overflow-hidden rounded-lg border text-xs">
                  <summary className="cursor-pointer px-4 py-3 font-medium transition-colors hover:bg-muted/50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring">{t("keyDashboard.install.previewScript")}</summary>
                  <pre tabIndex={0} aria-label={t("keyDashboard.install.previewScript")} className="max-h-80 overflow-auto border-t bg-muted/30 p-4 leading-relaxed focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"><code>{script.replaceAll(apiKey, "YOUR_API_KEY")}</code></pre>
                </details>
              </div>
            </details>
          ) : null}
          {restore}
        </div>
      </div>
      <ConfirmDialog
        open={confirming}
        title={t("keyDashboard.install.keepLoginConfirmTitle")}
        description={t("keyDashboard.install.keepLoginConfirmDescription")}
        confirmLabel={t("keyDashboard.install.keepLoginConfirmAction")}
        onConfirm={(event) => settleConfirmation(event.currentTarget.closest<HTMLElement>("[role='alertdialog']"))}
        onOpenChange={(open) => {
          if (!open) settleConfirmation(false);
        }}
      >
        <KeepLoginWarning />
      </ConfirmDialog>
    </>
  );
}
