from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response, Security
from fastapi.responses import PlainTextResponse

from app.core.auth.dependencies import (
    require_dashboard_admin_access,
    set_dashboard_error_format,
    validate_usage_api_key,
)
from app.core.config.settings_cache import get_settings_cache
from app.core.exceptions import DashboardNotFoundError
from app.dependencies import ApiKeysContext, KeyDashboardContext, get_api_keys_context, get_key_dashboard_context
from app.modules.api_keys.service import ApiKeyData
from app.modules.key_dashboard.install import InstallPlatform, build_install_script
from app.modules.key_dashboard.schemas import (
    KeyDashboardGroupResponse,
    KeyDashboardOverviewResponse,
    KeyDashboardProfile,
    KeyDashboardRequestLogsResponse,
    KeyDashboardUsageTrendResponse,
)
from app.modules.model_sources.websocket_capability import source_only_key_supports_websockets
from app.modules.proxy._service.support import configured_upstream_stream_transport
from app.modules.proxy.api import build_key_usage_response

router = APIRouter(
    prefix="/api/key-dashboard",
    tags=["key-dashboard"],
    dependencies=[Depends(set_dashboard_error_format)],
)


async def _require_existing_key(
    key_id: str,
    response: Response,
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
) -> None:
    # Request logs outlive their key, so every route has to check the key itself.
    if not await context.service.key_exists(key_id):
        raise DashboardNotFoundError("API key not found")
    response.headers["Cache-Control"] = "private, no-store"


# The only key-dashboard routes that take a key selector. Order matters: authorize before looking the key up.
admin_router = APIRouter(
    prefix="/api/api-keys/{key_id}/dashboard",
    tags=["dashboard"],
    dependencies=[
        Depends(require_dashboard_admin_access),
        Depends(set_dashboard_error_format),
        Depends(_require_existing_key),
    ],
)


@router.get("/group", response_model=KeyDashboardGroupResponse)
async def get_key_dashboard_group(
    response: Response,
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
    api_key: ApiKeyData = Security(validate_usage_api_key),
) -> KeyDashboardGroupResponse:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"
    return await context.service.get_group_usage(api_key.id)


@router.get("/usage-trend", response_model=KeyDashboardUsageTrendResponse)
async def get_key_dashboard_usage_trend(
    response: Response,
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
    api_key: ApiKeyData = Security(validate_usage_api_key),
) -> KeyDashboardUsageTrendResponse:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"
    return await context.service.get_usage_trend(api_key.id)


@router.get("/install-script", response_class=PlainTextResponse)
async def get_key_dashboard_install_script(
    request: Request,
    platform: InstallPlatform = Query(),
    scheme: Literal["https"] | None = Query(default=None),
    keep_login: bool = Query(default=False),
    api_key: ApiKeyData = Security(validate_usage_api_key),
) -> PlainTextResponse:
    # Validation above authenticates this exact header; never accept a key selector.
    credential = request.headers["authorization"].partition(" ")[2]
    preferred_models = [api_key.enforced_model] if api_key.enforced_model else list(api_key.allowed_models or ())
    # A browser can preserve public HTTPS across an HTTP ingress without changing
    # the credential destination or broadening the application's proxy trust.
    base_url = request.base_url.replace(scheme="https") if scheme == "https" else request.base_url
    settings = await get_settings_cache().get()
    supports_websockets = configured_upstream_stream_transport(
        settings
    ) != "http" and await source_only_key_supports_websockets(api_key)
    script = build_install_script(
        platform=platform,
        api_key=credential,
        base_url=f"{str(base_url).rstrip('/')}/backend-api/codex",
        keep_login=keep_login,
        preferred_models=preferred_models,
        supports_websockets=supports_websockets,
    )
    extension = "ps1" if platform == "windows" else "sh"
    return PlainTextResponse(
        script,
        headers={
            "Cache-Control": "private, no-store",
            "Vary": "Authorization",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'attachment; filename="codex-lb-{platform}.{extension}"',
        },
    )


@router.get("/profile", response_model=KeyDashboardProfile)
async def get_key_dashboard_profile(
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
    api_key: ApiKeyData = Security(validate_usage_api_key),
) -> KeyDashboardProfile:
    return context.service.get_profile(api_key)


@router.get("/request-logs", response_model=KeyDashboardRequestLogsResponse)
async def get_key_dashboard_request_logs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
    api_key: ApiKeyData = Security(validate_usage_api_key),
) -> KeyDashboardRequestLogsResponse:
    return await context.service.list_recent_requests(
        api_key_id=api_key.id,
        limit=limit,
        offset=offset,
    )


@admin_router.get("/overview", response_model=KeyDashboardOverviewResponse)
async def get_admin_key_dashboard_overview(
    key_id: str,
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
    api_keys: ApiKeysContext = Depends(get_api_keys_context),
) -> KeyDashboardOverviewResponse:
    api_key = await api_keys.service.find_key(key_id)
    usage = None if api_key is None else await build_key_usage_response(api_key, persist_resets=False)
    if api_key is None or usage is None:
        raise DashboardNotFoundError("API key not found")
    return KeyDashboardOverviewResponse(profile=context.service.get_profile(api_key), usage=usage)


@admin_router.get("/request-logs", response_model=KeyDashboardRequestLogsResponse)
async def get_admin_key_dashboard_request_logs(
    key_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
) -> KeyDashboardRequestLogsResponse:
    return await context.service.list_recent_requests(api_key_id=key_id, limit=limit, offset=offset)


@admin_router.get("/group", response_model=KeyDashboardGroupResponse)
async def get_admin_key_dashboard_group(
    key_id: str,
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
) -> KeyDashboardGroupResponse:
    return await context.service.get_group_usage(key_id)


@admin_router.get("/usage-trend", response_model=KeyDashboardUsageTrendResponse)
async def get_admin_key_dashboard_usage_trend(
    key_id: str,
    context: KeyDashboardContext = Depends(get_key_dashboard_context),
) -> KeyDashboardUsageTrendResponse:
    return await context.service.get_usage_trend(key_id)
