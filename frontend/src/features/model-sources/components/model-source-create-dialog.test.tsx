import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { renderWithProviders } from "@/test/utils";

import { ModelSourceCreateDialog } from "./model-source-create-dialog";

const REASONING_ON = {
  supports_reasoning: true,
  supported_reasoning_levels: ["low", "medium", "high"],
  default_reasoning_level: "medium",
};

async function setup(onSubmit = vi.fn().mockResolvedValue(undefined)) {
  const user = userEvent.setup();
  renderWithProviders(
    <ModelSourceCreateDialog open busy={false} onOpenChange={vi.fn()} onSubmit={onSubmit} />,
  );
  await user.type(screen.getByLabelText("Name"), "local");
  await user.type(screen.getByLabelText("Base URL"), "http://127.0.0.1:8000/v1");
  await user.type(screen.getByLabelText("Models"), "a, b");
  return { onSubmit, user };
}

describe("ModelSourceCreateDialog", () => {
  it("submits reasoning per model", async () => {
    const { onSubmit, user } = await setup();

    await user.click(screen.getByRole("checkbox", { name: "Reasoning: b" }));
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const [a, b] = onSubmit.mock.calls[0][0].models;
    expect(a).toMatchObject({ model: "a", rawMetadataJson: null });
    expect(JSON.parse(b.rawMetadataJson)).toEqual(REASONING_ON);
  });

  it("forgets a removed model's reasoning once the source is created", async () => {
    const { onSubmit, user } = await setup();
    const models = screen.getByLabelText("Models");

    await user.click(screen.getByRole("checkbox", { name: "Reasoning: a" }));
    await user.click(screen.getByRole("checkbox", { name: "Reasoning: b" }));
    await user.clear(models);
    await user.type(models, "b");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    await user.type(models, ", a");

    expect(screen.getByRole("checkbox", { name: "Reasoning: a" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Reasoning: b" })).toBeChecked();
  });

  it("keeps a removed model's reasoning when creating the source fails", async () => {
    const { onSubmit, user } = await setup(vi.fn().mockRejectedValue(new Error("unreachable")));
    const models = screen.getByLabelText("Models");

    await user.click(screen.getByRole("checkbox", { name: "Reasoning: a" }));
    await user.clear(models);
    await user.type(models, "b");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    await user.type(models, ", a");

    expect(screen.getByRole("checkbox", { name: "Reasoning: a" })).toBeChecked();
  });
});
