import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { LimitRuleCreate } from "@/features/api-keys/schemas";
import { createAccountSummary, createApiKey } from "@/test/mocks/factories";
import { server } from "@/test/mocks/server";
import { renderWithProviders } from "@/test/utils";

import { ApiKeyEditDialog } from "./api-key-edit-dialog";
import { hasLimitRuleChanges } from "./limit-rules-utils";

describe("ApiKeyEditDialog", () => {
  it.each(["", "Team B"])("updates group membership to %s", async (group) => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(<ApiKeyEditDialog open busy={false} apiKey={createApiKey({ usageGroup: "Team A" })} onOpenChange={vi.fn()} onSubmit={onSubmit} />);
    expect(screen.getByLabelText("Usage group")).toHaveValue("Team A");
    await user.clear(screen.getByLabelText("Usage group"));
    if (group) await user.type(screen.getByLabelText("Usage group"), group);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ usageGroup: group || null })));
  });

  function ControlledApiKeyEditDialog({
    apiKey = createApiKey({ allowedModels: [] }),
  }: {
    apiKey?: ReturnType<typeof createApiKey>;
  }) {
    const [open, setOpen] = useState(true);
    return (
      <ApiKeyEditDialog
        open={open}
        busy={false}
        apiKey={apiKey}
        onOpenChange={setOpen}
        onSubmit={vi.fn().mockResolvedValue(undefined)}
      />
    );
  }

  it("labels the reasoning effort trigger with its field and state", () => {
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedReasoningEfforts: ["low"] })}
        onOpenChange={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Allowed efforts: 1 effort selected" }),
    ).toBeInTheDocument();
  });

  it("omits limits from payload when only name changes", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const apiKey = createApiKey();

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={apiKey}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const nameInput = screen.getByLabelText("Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Renamed key");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect(payload.name).toBe("Renamed key");
    expect(payload.applyToCodexModel).toBe(false);
    expect("assignedAccountIds" in payload).toBe(false);
    expect("limits" in payload).toBe(false);
    expect("allowedModels" in payload).toBe(false);
    expect("allowedImageModels" in payload).toBe(false);
  });

  it.each([
    ["turning images off", null, [], async (user: ReturnType<typeof userEvent.setup>) => {
      await user.click(screen.getByLabelText("Turn off the Images API for this key"));
      expect(screen.getByRole("button", { name: "Images API off" })).toBeDisabled();
    }],
    ["turning images back on", [], null, async (user: ReturnType<typeof userEvent.setup>) => {
      await user.click(screen.getByLabelText("Turn off the Images API for this key"));
      expect(screen.getByRole("button", { name: "All image models" })).toBeEnabled();
    }],
    ["removing the last name", ["gpt-image-2"], null, async (user: ReturnType<typeof userEvent.setup>) => {
      await user.click(screen.getByText("gpt-image-2").querySelector("button")!);
    }],
  ])("sends only the image policy after %s", async (_action, saved, sent, act) => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedImageModels: saved })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    await act(user);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    const payload = onSubmit.mock.calls[0][0];
    expect(payload.allowedImageModels).toEqual(sent);
    expect("allowedImageModels" in payload).toBe(true);
    expect("allowedModels" in payload).toBe(false);
  });

  it("sends only the regular models when only they change", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedModels: ["gpt-5.1", "gpt-5.2"], allowedImageModels: ["gpt-image-2"] })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    await user.click(screen.getByText("gpt-5.2").querySelector("button")!);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].allowedModels).toEqual(["gpt-5.1"]);
    expect("allowedImageModels" in onSubmit.mock.calls[0][0]).toBe(false);
  });

  it("keeps the image names an older replica still mixes into the regular list", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedModels: ["gpt-5.1", "gpt-5.2", "gpt-image-2"], allowedImageModels: undefined })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    expect(screen.getAllByText("gpt-image-2")).toHaveLength(1);
    await user.click(screen.getByText("gpt-5.2").querySelector("button")!);
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].allowedModels).toEqual(["gpt-5.1", "gpt-image-2"]);
    expect("allowedImageModels" in onSubmit.mock.calls[0][0]).toBe(false);
  });

  it("leaves inherited image names to the server when regular models are added", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedModels: ["gpt-image-2"], allowedImageModels: ["gpt-image-2"] })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    await user.click(await screen.findByRole("button", { name: "No regular models" }));
    await user.click(await screen.findByRole("menuitemcheckbox", { name: "gpt-5.1" }));
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].allowedModels).toEqual(["gpt-5.1"]);
    expect("allowedImageModels" in onSubmit.mock.calls[0][0]).toBe(false);
  });

  it("sends no regular models when a selection is undone in a list with repeated names", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedModels: ["gpt-5.2", "gpt-5.2"], allowedImageModels: null })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    await user.click(await screen.findByRole("button", { name: "1 model selected" }));
    const model = await screen.findByRole("menuitemcheckbox", { name: "gpt-5.1" });
    await user.click(model);
    expect(model).toBeChecked();
    await user.click(model);
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect("allowedModels" in onSubmit.mock.calls[0][0]).toBe(false);
  });

  it("edits an older list of image names only under the image models", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedModels: ["gpt-image-2"], allowedImageModels: ["gpt-image-2"] })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );
    expect(screen.getAllByText("gpt-image-2")).toHaveLength(1);
    await user.click(await screen.findByRole("button", { name: "No regular models" }));
    const all = await screen.findByRole("menuitemcheckbox", { name: "All models" });
    expect(all).not.toBeChecked();
    await user.click(all);
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0].allowedModels).toBeNull();
    expect("allowedImageModels" in onSubmit.mock.calls[0][0]).toBe(false);
  });

  it("resets usage only after confirmation", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey()}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Reset usage" }));
    expect(onSubmit).not.toHaveBeenCalled();

    const confirm = await screen.findByRole("alertdialog");
    await user.click(within(confirm).getByRole("button", { name: "Reset" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledWith({ resetUsage: true });
    });
  });

  it("hides reset usage when the key has no limits", () => {
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ limits: [] })}
        onOpenChange={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.queryByRole("button", { name: "Reset usage" })).not.toBeInTheDocument();
  });

  it("omits limits from payload when only isActive changes", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const apiKey = createApiKey();

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={apiKey}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const activeRow = screen.getByText("Active").closest("div");
    if (!activeRow) throw new Error("Active row not found");
    await user.click(within(activeRow).getByRole("switch"));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect(payload.isActive).toBe(false);
    expect("assignedAccountIds" in payload).toBe(false);
    expect("limits" in payload).toBe(false);
  });

  it("renders and clears the transport policy override", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const apiKey = createApiKey({ transportPolicyOverride: "always_http" });

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={apiKey}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    expect(screen.getByRole("combobox", { name: "HTTP client routing" })).toHaveTextContent(
      "Prefer request/response",
    );

    await user.click(screen.getByRole("combobox", { name: "HTTP client routing" }));
    await user.click(await screen.findByRole("option", { name: "Follow global default" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][0].transportPolicyOverride).toBeNull();
  });

  it("includes limits when actual limit values change", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const apiKey = createApiKey();

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={apiKey}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const tokenLimitInput = screen.getByDisplayValue(String(apiKey.limits[0].maxValue));
    await user.clear(tokenLimitInput);
    await user.type(tokenLimitInput, "999999");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect("assignedAccountIds" in payload).toBe(false);
    expect(payload.limits).toEqual([
      {
        limitType: "total_tokens",
        limitWindow: "weekly",
        maxValue: 999999,
        modelFilter: null,
      },
    ]);
  });

  it("keeps the dialog open when submit fails", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockRejectedValue(new Error("boom update"));
    const onOpenChange = vi.fn();

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey()}
        onOpenChange={onOpenChange}
        onSubmit={onSubmit}
      />,
    );

    const nameInput = screen.getByLabelText("Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Renamed key");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { name: "Edit API key" })).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Renamed key");
  });

  it("preserves a malformed fail-closed reasoning policy on unrelated edits", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ allowedReasoningEfforts: [] })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const nameInput = screen.getByLabelText("Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Renamed malformed-policy key");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][0].name).toBe("Renamed malformed-policy key");
    expect("allowedReasoningEfforts" in onSubmit.mock.calls[0][0]).toBe(false);
  });

  it("submits selected assigned accounts", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    server.use(
      http.get("/api/accounts", () =>
        HttpResponse.json({
          accounts: [
            createAccountSummary(),
            createAccountSummary({
              accountId: "acc_secondary",
              email: "secondary@example.com",
              displayName: "secondary@example.com",
            }),
          ],
        }),
      ),
    );

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey()}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(await screen.findByRole("button", { name: "All accounts" }));
    await user.click(screen.getByRole("menuitemcheckbox", { name: /primary@example\.com/i }));
    await user.click(screen.getByRole("menuitemcheckbox", { name: /secondary@example\.com/i }));
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect(payload.assignedAccountIds).toEqual(["acc_primary", "acc_secondary"]);
  });

  it("submits reserved accounts only when the selection changes", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    server.use(
      http.get("/api/accounts", () =>
        HttpResponse.json({
          accounts: [
            createAccountSummary(),
            createAccountSummary({
              accountId: "acc_secondary",
              email: "secondary@example.com",
              displayName: "secondary@example.com",
            }),
          ],
        }),
      ),
    );

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ reservedAccountIds: ["acc_primary"] })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });
    expect("reservedAccountIds" in onSubmit.mock.calls[0][0]).toBe(false);

    await user.click(await screen.findByRole("button", { name: "1 account selected" }));
    await user.click(screen.getByRole("menuitemcheckbox", { name: /secondary@example\.com/i }));
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(2);
    });
    expect(onSubmit.mock.calls[1][0].reservedAccountIds).toEqual(["acc_primary", "acc_secondary"]);

    await user.click(await screen.findByRole("button", { name: "2 accounts selected" }));
    await user.click(screen.getByRole("menuitemcheckbox", { name: "No reserved accounts" }));
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(3);
    });
    expect(onSubmit.mock.calls[2][0].reservedAccountIds).toEqual([]);
  });

  it("keeps the dialog open when selecting portalled model and account menu items", async () => {
    const user = userEvent.setup();
    server.use(
      http.get("/api/accounts", () =>
        HttpResponse.json({
          accounts: [
            createAccountSummary(),
            createAccountSummary({
              accountId: "acc_secondary",
              email: "secondary@example.com",
              displayName: "secondary@example.com",
            }),
          ],
        }),
      ),
    );

    renderWithProviders(<ControlledApiKeyEditDialog />);

    await user.click(await screen.findByRole("button", { name: "All models" }));
    await user.click(await screen.findByRole("menuitemcheckbox", { name: "gpt-5.1" }));
    await user.keyboard("{Escape}");

    expect(await screen.findByRole("dialog", { name: "Edit API key" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1 model selected" })).toBeInTheDocument();

    await user.click(await screen.findByRole("button", { name: "All accounts" }));
    await user.click(await screen.findByRole("menuitemcheckbox", { name: /primary@example\.com/i }));
    await user.keyboard("{Escape}");

    expect(await screen.findByRole("dialog", { name: "Edit API key" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1 account selected" })).toBeInTheDocument();
  });

  it("omits assigned accounts when editing an unrelated field", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ assignedAccountIds: ["acc_primary"] })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const nameInput = screen.getByLabelText("Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Renamed key");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect(payload.name).toBe("Renamed key");
    expect("assignedAccountIds" in payload).toBe(false);
  });

  it("submits an empty assigned account list when clearing scoped accounts", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ assignedAccountIds: ["acc_primary"] })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(await screen.findByRole("button", { name: "1 account selected" }));
    await user.click(screen.getByRole("menuitemcheckbox", { name: "All accounts" }));
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect(payload.assignedAccountIds).toEqual([]);
  });

  it("submits an empty assigned account list when a scoped key loses its assigned accounts", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({
          accountAssignmentScopeEnabled: true,
          assignedAccountIds: [],
        })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const nameInput = screen.getByLabelText("Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Renamed key");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect(payload.name).toBe("Renamed key");
    expect(payload.assignedAccountIds).toEqual([]);
  });

  it("keeps a deny-all source scope when editing an unrelated field", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({
          sourceAssignmentScopeEnabled: true,
          assignedSourceIds: [],
        })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    const nameInput = screen.getByLabelText("Name");
    await user.clear(nameInput);
    await user.type(nameInput, "Renamed key");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    const payload = onSubmit.mock.calls[0][0];
    expect(payload.name).toBe("Renamed key");
    expect("assignedSourceIds" in payload).toBe(false);
  });

  it("submits an empty source list when explicitly removing a deny-all source scope", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({
          sourceAssignmentScopeEnabled: true,
          assignedSourceIds: [],
        })}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(
      screen.getByRole("checkbox", { name: "Remove source restriction (allow all sources)" }),
    );
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][0].assignedSourceIds).toEqual([]);
  });

  it("submits the codex /model checkbox value", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey()}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(screen.getByRole("checkbox", { name: "Apply to codex /model" }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][0].applyToCodexModel).toBe(true);
  });

  it("shows the stored codex /model checkbox value", () => {
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ applyToCodexModel: true })}
        onOpenChange={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.getByRole("checkbox", { name: "Apply to codex /model" })).toBeChecked();
  });

  it("submits opportunistic traffic class", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey()}
        onOpenChange={vi.fn()}
        onSubmit={onSubmit}
      />,
    );

    await user.click(screen.getByRole("combobox", { name: /traffic class/i }));
    await user.click(await screen.findByRole("option", { name: /opportunistic/i }));
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    expect(onSubmit.mock.calls[0][0].trafficClass).toBe("opportunistic");
  });

  it("shows the stored traffic class value", () => {
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ trafficClass: "opportunistic" })}
        onOpenChange={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );

    const trafficClassSelect = screen.getByRole("combobox", { name: /traffic class/i });
    expect(trafficClassSelect).toHaveTextContent("Opportunistic");
  });

  it("shows the stored Ultrafast service tier", () => {
    renderWithProviders(
      <ApiKeyEditDialog
        open
        busy={false}
        apiKey={createApiKey({ enforcedServiceTier: "ultrafast" })}
        onOpenChange={vi.fn()}
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.getByRole("combobox", { name: /enforced service tier/i })).toHaveTextContent("Ultrafast");
  });
});

describe("hasLimitRuleChanges", () => {
  it("treats reordered identical rule sets as unchanged", () => {
    const initial: LimitRuleCreate[] = [
      { limitType: "total_tokens", limitWindow: "weekly", maxValue: 1000, modelFilter: null },
      { limitType: "cost_usd", limitWindow: "monthly", maxValue: 1_500_000, modelFilter: "gpt-5.1" },
    ];
    const reordered: LimitRuleCreate[] = [initial[1], initial[0]];

    expect(hasLimitRuleChanges(initial, reordered)).toBe(false);
  });
});
