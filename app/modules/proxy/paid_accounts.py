"""Account scope for requests that ChatGPT serves only on paid plans."""

from __future__ import annotations

from app.db.models import AccountStatus
from app.modules.proxy.load_balancer import NO_PLAN_SUPPORT_FOR_MODEL, AccountSelection
from app.modules.proxy.repo_bundle import ProxyRepoFactory

_UNUSABLE_STATUSES = (AccountStatus.PAUSED, AccountStatus.DEACTIVATED, AccountStatus.REAUTH_REQUIRED)


async def paid_account_scope(repo_factory: ProxyRepoFactory, scoped_account_ids: set[str] | None) -> set[str]:
    """Usable accounts on a plan other than ``free``, inside the API key scope when there is one."""
    async with repo_factory() as repos:
        paid_account_ids = set(
            await repos.accounts.list_account_ids(excluded_statuses=_UNUSABLE_STATUSES, excluded_plan_types=("free",))
        )
    return paid_account_ids if scoped_account_ids is None else scoped_account_ids & paid_account_ids


def no_paid_account_selection() -> AccountSelection:
    return AccountSelection(
        account=None,
        error_message="Image generation needs a paid ChatGPT account, and none is available",
        error_code=NO_PLAN_SUPPORT_FOR_MODEL,
    )
