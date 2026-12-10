import { useState } from "react";

/**
 * Form text seeded from saved settings. When a saved field changes, only that
 * field is seeded again: saving or resetting one setting keeps what was typed
 * into the others.
 */
export function useSeededDraft<T extends Record<string, string>>(saved: T) {
  const [state, setState] = useState({ saved, draft: saved });
  const changed = Object.entries(saved).filter(([field, value]) => value !== state.saved[field]);
  if (changed.length > 0) {
    setState({ saved, draft: { ...state.draft, ...Object.fromEntries(changed) } });
  }
  const updateDraft = (patch: Partial<T>) =>
    setState((current) => ({ ...current, draft: { ...current.draft, ...patch } }));
  return [state.draft, updateDraft] as const;
}
