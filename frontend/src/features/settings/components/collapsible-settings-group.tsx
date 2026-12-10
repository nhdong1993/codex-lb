import { ChevronRight } from "lucide-react";
import type { QueryKey } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { useScrollToAnchor } from "@/features/settings/hooks/use-scroll-to-anchor";
import { cn } from "@/lib/utils";

/** i18n keys of the trigger's heading, sub-line and open/close labels. */
export type SettingsGroupLabelKeys = {
  title: string;
  description: string;
  show: string;
  hide: string;
};

export type CollapsibleSettingsGroupProps = {
  children: ReactNode;
  defaultOpen?: boolean;
  scrollToId?: string;
  waitForQueryKeys?: readonly QueryKey[];
  labels: SettingsGroupLabelKeys;
  /** Interpolation values for `labels.description` (a status summary counts things). */
  descriptionValues?: Record<string, string | number>;
  /** Applied to the sub-line, so a group can assert what its collapsed copy says. */
  descriptionTestId?: string;
};

/**
 * Collapsed-by-default container. Children are unmounted while the group is
 * closed, so their data queries only fire once somebody expands it.
 */
export function CollapsibleSettingsGroup({
  children,
  defaultOpen = false,
  scrollToId,
  waitForQueryKeys,
  labels,
  descriptionValues,
  descriptionTestId,
}: CollapsibleSettingsGroupProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(defaultOpen);
  useScrollToAnchor(open ? scrollToId : undefined, waitForQueryKeys);

  return (
    <Collapsible open={open} onOpenChange={setOpen} className="rounded-xl border bg-card">
      <CollapsibleTrigger
        aria-label={open ? t(labels.hide) : t(labels.show)}
        className="flex w-full items-center gap-3 rounded-xl p-5 text-left transition-colors hover:bg-muted/40"
      >
        <ChevronRight
          aria-hidden="true"
          className={cn("h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-200", open && "rotate-90")}
        />
        <span className="min-w-0">
          <span className="block text-sm font-semibold tracking-tight">{t(labels.title)}</span>
          <span data-testid={descriptionTestId} className="mt-0.5 block text-xs text-muted-foreground">
            {t(labels.description, descriptionValues)}
          </span>
        </span>
      </CollapsibleTrigger>
      <CollapsibleContent className="space-y-4 border-t p-4">
        {children}
      </CollapsibleContent>
    </Collapsible>
  );
}
