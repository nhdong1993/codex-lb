import { Tabs } from "radix-ui";
import { useTranslation } from "react-i18next";

export function KeyDashboardTabList({ tabs }: { tabs: readonly ("overview" | "group" | "install")[] }) {
  const { t } = useTranslation();
  return (
    <Tabs.List aria-label={t("keyDashboard.title")} className="flex gap-1 border-b">
      {tabs.map((tab) => (
        <Tabs.Trigger
          key={tab}
          value={tab}
          className="border-b-2 border-transparent px-5 py-3 text-sm font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring data-[state=active]:border-primary data-[state=active]:text-foreground"
        >
          {t(`keyDashboard.tabs.${tab}`)}
        </Tabs.Trigger>
      ))}
    </Tabs.List>
  );
}
