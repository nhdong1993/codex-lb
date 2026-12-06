import type { TFunction } from "i18next";
import { toast } from "sonner";

import { isLocalSignOutConfirmed, useAuthStore } from "@/features/auth/hooks/use-auth";
import { ApiError } from "@/lib/api-client";
import { getErrorMessageOrNull } from "@/utils/errors";

/**
 * Triggers "Log out everywhere" from UI entry points and surfaces a localized
 * notification on failure that survives the local sign-out transition.
 */
export async function runLogoutEverywhere(t: TFunction): Promise<void> {
  try {
    await useAuthStore.getState().logoutEverywhere();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      // Reserve local-sign-out wording for a completed, authoritative unauthenticated
      // session read; pending, failed, superseded, or still-authenticated states (such
      // as trusted-header proxies) must report that sign-out was not completed.
      if (isLocalSignOutConfirmed()) {
        toast.warning(t("auth.logoutEverywhere.otherDevicesUnconfirmed"));
      } else {
        toast.error(t("auth.logoutEverywhere.notCompleted"));
      }
      return;
    }
    toast.error(getErrorMessageOrNull(error) ?? t("auth.logoutEverywhere.failed"));
  }
}
