import type { LucideIcon } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import type { SettingsSectionId } from "@/features/settings/advanced-settings-deeplink";
import { cn } from "@/lib/utils";

const GROUPS = ["basics", "advanced"] as const;

export type SettingsNavItem = {
  id: SettingsSectionId;
  group: (typeof GROUPS)[number];
  icon: LucideIcon;
};

/** Section links: a sticky rail on wide screens, a sideways-scrolling strip below `lg`. */
export function SettingsNav({ items, activeId }: { items: readonly SettingsNavItem[]; activeId: SettingsSectionId }) {
  const { t } = useTranslation();
  const navRef = useRef<HTMLElement>(null);

  useEffect(() => {
    // Only the strip moves: `scrollIntoView` could also move the page.
    const nav = navRef.current;
    const link = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    if (nav && link) {
      nav.scrollLeft = link.offsetLeft - (nav.clientWidth - link.offsetWidth) / 2;
    }
  }, [activeId]);

  return (
    <nav
      ref={navRef}
      aria-label={t("settings.nav.aria")}
      className="relative flex gap-1 overflow-x-auto rounded-xl border bg-card p-1.5 lg:sticky lg:top-20 lg:flex-col lg:gap-3 lg:p-2"
    >
      {GROUPS.map((group) => (
        <div key={group} className="flex shrink-0 gap-1 lg:flex-col">
          <p
            id={`settings-nav-${group}`}
            className="sr-only text-[11px] font-medium uppercase tracking-wider text-muted-foreground lg:not-sr-only lg:px-2.5 lg:pt-1"
          >
            {t(`settings.nav.${group}`)}
          </p>
          <ul aria-labelledby={`settings-nav-${group}`} className="flex gap-1 lg:flex-col">
            {items
              .filter((item) => item.group === group)
              .map(({ id, icon: Icon }) => (
                <li key={id}>
                  <Link
                    to={`/settings?section=${id}`}
                    aria-current={id === activeId ? "page" : undefined}
                    className={cn(
                      "flex h-8 items-center gap-2 whitespace-nowrap rounded-md px-2.5 text-xs font-medium transition-colors",
                      id === activeId
                        ? "bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
                    )}
                  >
                    <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    {t(`settings.nav.${id}`)}
                  </Link>
                </li>
              ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}
