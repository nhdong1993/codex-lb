import { useState } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ClientAppTagSettings } from "@/features/settings/components/client-app-tag-settings";
import type { ClientAppTag } from "@/features/settings/schemas";
import { ApiError } from "@/lib/api-client";

const studio: ClientAppTag = { match: "android studio", label: "Android Studio", color: "sky" };
const omp: ClientAppTag = { match: "omp", label: "OMP", color: "red" };

function setup(tags: ClientAppTag[] = [studio, omp], onSave = vi.fn().mockResolvedValue(undefined), busy = false) {
  render(<ClientAppTagSettings tags={tags} busy={busy} onSave={onSave} />);
  return { user: userEvent.setup(), onSave };
}

describe("ClientAppTagSettings", () => {
  it("adds an app with a preview and returns focus to the button", async () => {
    const { user, onSave } = setup();
    await user.click(screen.getByRole("button", { name: "Add app" }));
    const dialog = screen.getByRole("dialog");

    await user.type(within(dialog).getByLabelText("App name or user agent"), "Nep_Studio/1.0 (x)");
    await user.type(within(dialog).getByLabelText("Tag label"), " Nep ");
    await user.click(within(dialog).getByRole("radio", { name: "rose" }));
    expect(within(dialog).getByTestId("client-app-tag-preview")).toHaveTextContent("Nep");
    expect(within(dialog).getByTestId("client-app-tag-preview").className).toContain("rose");
    await user.click(within(dialog).getByRole("button", { name: "Save" }));

    expect(onSave).toHaveBeenCalledWith([studio, omp, { match: "Nep_Studio/1.0 (x)", label: "Nep", color: "rose" }]);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Add app" })).toHaveFocus();
  });

  it("edits one app in place", async () => {
    const { user, onSave } = setup();
    await user.click(screen.getByRole("button", { name: "Edit Android Studio" }));
    const label = screen.getByLabelText("Tag label");
    expect(label).toHaveValue("Android Studio");
    expect(screen.getByRole("radio", { name: "sky" })).toBeChecked();

    await user.clear(label);
    await user.type(label, "Studio");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(onSave).toHaveBeenCalledWith([{ ...studio, label: "Studio" }, omp]);
  });

  it("removes an app after confirmation", async () => {
    const { user, onSave } = setup();
    await user.click(screen.getByRole("button", { name: "Remove OMP" }));
    expect(onSave).not.toHaveBeenCalled();
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Remove" }));

    expect(onSave).toHaveBeenCalledWith([studio]);
  });

  it("edits and removes the same app after another administrator changed the list", async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    const { rerender } = render(<ClientAppTagSettings tags={[studio, omp]} busy={false} onSave={onSave} />);
    const reloaded = [{ match: "new", label: "New", color: "pink" as const }, { ...omp }];

    await user.click(screen.getByRole("button", { name: "Edit OMP" }));
    rerender(<ClientAppTagSettings tags={reloaded} busy={false} onSave={onSave} />);
    await user.type(screen.getByLabelText("Tag label"), "!");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenLastCalledWith([reloaded[0], { ...omp, label: "OMP!" }]);

    await user.click(await screen.findByRole("button", { name: "Remove OMP" }));
    rerender(<ClientAppTagSettings tags={[{ ...omp }, studio]} busy={false} onSave={onSave} />);
    await user.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Remove" }));
    expect(onSave).toHaveBeenLastCalledWith([studio]);
  });

  it.each([
    ["removed", []],
    ["changed", [{ ...omp, color: "blue" as const }]],
  ])("does not save over an app that another administrator %s", async (_what, reloaded) => {
    const onSave = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();
    const { rerender } = render(<ClientAppTagSettings tags={[omp]} busy={false} onSave={onSave} />);
    await user.click(screen.getByRole("button", { name: "Edit OMP" }));
    rerender(<ClientAppTagSettings tags={reloaded} busy={false} onSave={onSave} />);
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(screen.getByRole("alert")).toHaveTextContent("This tag was changed elsewhere. Close this window and try again.");
    expect(onSave).not.toHaveBeenCalled();
  });

  it("counts label characters the way the server does", async () => {
    const { user, onSave } = setup([]);
    await user.click(screen.getByRole("button", { name: "Add app" }));
    await user.type(screen.getByLabelText("App name or user agent"), "omp");
    const label = screen.getByLabelText("Tag label");
    for (const invalid of ["   ", "x".repeat(33), "a\u2028b"]) {
      fireEvent.change(label, { target: { value: invalid } });
      await user.click(screen.getByRole("button", { name: "Save" }));
      expect(screen.getByRole("alert")).toHaveTextContent("Enter 1 to 32 characters on one line.");
    }
    expect(onSave).not.toHaveBeenCalled();

    fireEvent.change(label, { target: { value: ` ${"🚀".repeat(32)} ` } });
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenCalledWith([{ match: "omp", label: "🚀".repeat(32), color: "sky" }]);
  });

  it("moves focus to the add button when a rename replaced the edited row", async () => {
    const user = userEvent.setup();
    function Stateful() {
      const [tags, setTags] = useState([omp]);
      return <ClientAppTagSettings tags={tags} busy={false} onSave={async (next) => setTags(next as typeof tags)} />;
    }
    render(<Stateful />);
    await user.click(screen.getByRole("button", { name: "Edit OMP" }));
    await user.type(screen.getByLabelText("App name or user agent"), "2");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Add app" })).toHaveFocus();
  });

  it("rejects an app name that already has a tag before saving", async () => {
    const { user, onSave } = setup();
    await user.click(screen.getByRole("button", { name: "Add app" }));
    await user.type(screen.getByLabelText("App name or user agent"), " OMP ");
    await user.type(screen.getByLabelText("Tag label"), "Again");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(screen.getByText("This app already has a tag.")).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();
  });

  it("keeps the draft and explains when the server rejects the app name", async () => {
    const rejected = vi.fn().mockRejectedValue(new ApiError({ message: "x", status: 422, code: "validation_error" }));
    const { user } = setup([], rejected);
    await user.click(screen.getByRole("button", { name: "Add app" }));
    await user.type(screen.getByLabelText("App name or user agent"), "/1.0");
    await user.type(screen.getByLabelText("Tag label"), "Broken");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("No app name found here, or this app already has a tag.")).toBeInTheDocument();
    expect(screen.getByLabelText("Tag label")).toHaveValue("Broken");
  });

  it("closes with Escape without saving", async () => {
    const { user, onSave } = setup([]);
    expect(screen.getByText("No custom apps yet.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add app" }));
    await user.keyboard("{Escape}");

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();
  });

  it("disables every action while busy", () => {
    setup(undefined, undefined, true);
    for (const button of screen.getAllByRole("button")) {
      expect(button).toBeDisabled();
    }
  });
});
