import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CollapsibleSettingsGroup } from "@/features/settings/components/collapsible-settings-group";

const LABELS = { title: "Group", description: "Group description", show: "Show group", hide: "Hide group" };

describe("CollapsibleSettingsGroup", () => {
  it("scrolls once after preceding layout queries settle", async () => {
    let resolveLayoutQuery: ((value: string) => void) | undefined;
    let resolveUnrelatedQuery: ((value: string) => void) | undefined;
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const layoutQuery = queryClient.fetchQuery({
      queryKey: ["advanced-settings-layout"],
      queryFn: () =>
        new Promise<string>((resolve) => {
          resolveLayoutQuery = resolve;
        }),
    });
    const unrelatedQuery = queryClient.fetchQuery({
      queryKey: ["firewall", "list"],
      queryFn: () =>
        new Promise<string>((resolve) => {
          resolveUnrelatedQuery = resolve;
        }),
    });
    const scrollIntoView = vi.fn();
    const elementLookup = vi
      .spyOn(document, "getElementById")
      .mockReturnValue({ scrollIntoView } as unknown as HTMLElement);
    const animationFrame = vi
      .spyOn(window, "requestAnimationFrame")
      .mockImplementation((callback) => {
        callback(0);
        return 1;
      });

    const view = render(
      <QueryClientProvider client={queryClient}>
        <CollapsibleSettingsGroup
          defaultOpen
          labels={LABELS}
          scrollToId="firewall"
          waitForQueryKeys={[["advanced-settings-layout"]]}
        >
          <div id="firewall">Firewall</div>
        </CollapsibleSettingsGroup>
      </QueryClientProvider>,
      { wrapper: MemoryRouter },
    );

    expect(scrollIntoView).not.toHaveBeenCalled();

    await act(async () => {
      resolveLayoutQuery?.("ready");
      await layoutQuery;
    });

    await waitFor(() => expect(scrollIntoView).toHaveBeenCalledTimes(1));

    resolveUnrelatedQuery?.("ready");
    await unrelatedQuery;

    await queryClient.fetchQuery({
      queryKey: ["later-refresh"],
      queryFn: async () => "ready",
    });
    expect(scrollIntoView).toHaveBeenCalledTimes(1);

    view.unmount();

    animationFrame.mockRestore();
    elementLookup.mockRestore();
  });
});
