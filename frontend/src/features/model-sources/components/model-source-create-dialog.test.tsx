import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { describe, expect, it, vi } from "vitest";

import { renderWithProviders } from "@/test/utils";

import { ModelSourceCreateDialog } from "./model-source-create-dialog";

vi.mock("sonner", () => ({ toast: { error: vi.fn(), success: vi.fn() } }));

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

  it("submits the context window per model", async () => {
    const { onSubmit, user } = await setup();

    await user.type(screen.getByLabelText("Context Window: a"), "8192");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    const contexts = onSubmit.mock.calls[0][0].models.map((row: { contextWindow: number | null }) => row.contextWindow);
    expect(contexts).toEqual([8192, null]);
  });

  it("blocks creating with an invalid context window", async () => {
    const { onSubmit, user } = await setup();

    await user.type(screen.getByLabelText("Context Window: b"), "0");
    await user.click(screen.getByRole("button", { name: "Create" }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Context window of b must be a whole number from 1 to 2147483647."));
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("keeps settings entered while the create request is pending", async () => {
    let resolve: () => void = () => {};
    const { onSubmit, user } = await setup(
      vi.fn(() => new Promise<void>((done) => { resolve = done; })),
    );
    const models = screen.getByLabelText("Models");

    await user.clear(models);
    await user.type(models, "a");
    await user.type(screen.getByLabelText("Context Window: a"), "32768");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));

    await user.clear(screen.getByLabelText("Context Window: a"));
    await user.type(screen.getByLabelText("Context Window: a"), "8192");
    await user.type(models, ", b");
    await user.type(screen.getByLabelText("Context Window: b"), "4096");
    await user.click(screen.getByRole("checkbox", { name: "Reasoning: b" }));
    resolve();
    await waitFor(() => expect(screen.getByRole("button", { name: "Create" })).toBeEnabled());

    expect(screen.getByLabelText("Context Window: a")).toHaveValue("8192");
    expect(screen.getByLabelText("Context Window: b")).toHaveValue("4096");
    expect(screen.getByRole("checkbox", { name: "Reasoning: b" })).toBeChecked();
  });

  it("keeps a removed model's context after a failed create and forgets it after a successful one", async () => {
    const onSubmit = vi.fn().mockRejectedValueOnce(new Error("unreachable")).mockResolvedValue(undefined);
    const { user } = await setup(onSubmit);
    const models = screen.getByLabelText("Models");
    const contextA = () => screen.getByLabelText("Context Window: a");

    await user.type(contextA(), "128k");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("Context window of a must be a whole number from 1 to 2147483647."),
    );
    expect(onSubmit).not.toHaveBeenCalled();

    await user.clear(models);
    await user.type(models, "b");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    await user.type(models, ", a");
    expect(contextA()).toHaveValue("128k");

    await user.clear(models);
    await user.type(models, "b");
    await user.click(screen.getByRole("button", { name: "Create" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(2));
    await user.type(models, ", a");
    expect(contextA()).toHaveValue("");
  });
});
