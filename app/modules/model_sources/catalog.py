from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from dataclasses import replace

from app.core.openai.model_registry import (
    MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
    MODEL_SOURCE_KIND_SUBSCRIPTION,
    ReasoningLevel,
    UpstreamModel,
    get_model_registry,
)
from app.core.openai.requests import normalize_tool_type
from app.core.types import JsonValue
from app.core.utils.json_guards import is_json_list, is_json_mapping
from app.db.models import ModelSource, ModelSourceModel

DEFAULT_SOURCE_CONTEXT_WINDOW = 128_000
# Codex clients sort the picker by ascending priority; the catalogs number
# subscription models 1, 2, 3... by slug, so sources start well above.
SOURCE_MODEL_PRIORITY_BASE = 1000

# ``web_search_preview`` is the legacy alias for ``web_search``; request
# validation normalizes it, but accept both here so operator opt-in covers
# payloads regardless of normalization order. Codex interprets
# ``supports_search_tool: true`` as permission to emit ``tool_search`` for
# deferred MCP/tool discovery as well as web search.
_WEB_SEARCH_TOOL_TYPES = frozenset({"web_search", "web_search_preview"})
_SEARCH_TOOL_TYPES = frozenset({"web_search", "web_search_preview", "tool_search"})

# Codex parses ``default_verbosity`` as this enum and rejects the whole catalog
# on any other value, so an operator typo must not reach the wire.
_CODEX_VERBOSITY_LEVELS = frozenset({"low", "medium", "high"})

# Codex wire metadata keys safe to inherit from a matched subscription/registry
# model when the operator did not explicitly configure them on the source model.
# Deliberately excludes subscription-only identity/entitlement keys such as
# ``available_in_plans``, ``availability_nux``, ``upgrade``, ``visibility``, and
# ``service_tiers`` / ``additional_speed_tiers`` (which follow the source
# model's own per-model Fast switch / raw_metadata_json).
_INHERITED_CODEX_RAW_KEYS: frozenset[str] = frozenset(
    {
        "model_messages",
        "tool_mode",
        "multi_agent_version",
        "experimental_supported_tools",
        "use_responses_lite",
        "apply_patch_tool_type",
        "web_search_tool_type",
        "supports_search_tool",
        "supports_image_detail_original",
        "supports_experimental_context",
        "include_skills_usage_instructions",
        "include_apps_usage_instructions",
        "include_plugin_usage_instructions",
        "node_repl_auto_review_required",
        "node_repl_disabled",
        "requires_sandboxed_review",
        "auto_review_model_override",
        "comp_hash",
        "truncation_policy",
        "shell_type",
    }
)
_INHERITED_REASONING_RAW_KEYS: frozenset[str] = frozenset(
    {
        "default_reasoning_summary",
        "multi_agent_reasoning_effort",
        "reasoning_summary_format",
        "supports_reasoning_effort_updates",
        "supports_reasoning_summary_parameter",
    }
)


def _registry_metadata_lookup(
    metadata_models: Mapping[str, UpstreamModel] | None = None,
) -> Mapping[str, UpstreamModel]:
    if metadata_models is not None:
        return metadata_models
    registry = get_model_registry()
    merged = dict(registry.get_models_for_metadata())
    snapshot = registry.get_snapshot()
    if snapshot is not None:
        merged.update(snapshot.models)
    return merged


def _registry_lookup_candidates(source_model: ModelSourceModel, raw: Mapping[str, JsonValue]) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(slug: str) -> None:
        normalized = slug.strip()
        if not normalized or normalized in seen:
            return
        seen.add(normalized)
        candidates.append(normalized)
        if "/" in normalized:
            suffix = normalized.rsplit("/", 1)[1].strip()
            if suffix and suffix not in seen:
                seen.add(suffix)
                candidates.append(suffix)

    upstream = raw.get("upstream_model")
    if isinstance(upstream, str):
        _add(upstream)
    _add(source_model.model)
    return candidates


def _resolve_registry_base_model(
    source_model: ModelSourceModel,
    raw: Mapping[str, JsonValue],
    registry_models: Mapping[str, UpstreamModel],
) -> UpstreamModel | None:
    if not registry_models:
        return None
    lower_lookup: dict[str, UpstreamModel] | None = None
    for candidate in _registry_lookup_candidates(source_model, raw):
        matched = registry_models.get(candidate)
        if matched is None:
            if lower_lookup is None:
                lower_lookup = {key.strip().lower(): model for key, model in registry_models.items()}
            matched = lower_lookup.get(candidate.lower())
        if matched is not None and matched.source_kind == MODEL_SOURCE_KIND_SUBSCRIPTION:
            return matched
    return None


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _source_model_can_websocket(
    source: ModelSource,
    source_model: ModelSourceModel,
    raw: Mapping[str, JsonValue],
) -> bool:
    return bool(
        source.is_enabled
        and source.kind == MODEL_SOURCE_KIND_OPENAI_COMPATIBLE
        and source.supports_responses
        and source_model.is_enabled
        and source_model.supports_streaming
        and raw.get("prefer_websockets") is not False
    )


def source_websocket_models(sources: list[ModelSource]) -> dict[str, bool]:
    candidates: dict[str, list[bool]] = {}
    for source in sources:
        if not source.is_enabled or source.kind != "openai_compatible" or not source.supports_responses:
            continue
        for model in source.models:
            if model.is_enabled:
                # Native sources take WebSocket turns directly; the rest are
                # bridged over HTTP/SSE, which needs a streaming model unless
                # the operator explicitly opted out with prefer_websockets=false.
                raw = _raw_metadata(model)
                candidates.setdefault(model.model, []).append(
                    bool(model.supports_streaming) and raw.get("prefer_websockets") is not False
                )
    return {model: all(flags) for model, flags in candidates.items()}


def source_models_to_upstream_models(
    sources: list[ModelSource],
    *,
    websocket_capabilities: dict[str, bool] | None = None,
    metadata_models: Mapping[str, UpstreamModel] | None = None,
) -> list[UpstreamModel]:
    resolved_metadata = _registry_metadata_lookup(metadata_models)
    models: list[UpstreamModel] = []
    for source in sources:
        if not source.is_enabled:
            continue
        if source.kind != MODEL_SOURCE_KIND_OPENAI_COMPATIBLE:
            continue
        for source_model in source.models:
            if not source_model.is_enabled:
                continue
            upstream = _to_upstream_model(source, source_model, metadata_models=resolved_metadata)
            if websocket_capabilities is not None:
                raw = _raw_metadata(source_model)
                pool_prefers_ws = bool(
                    websocket_capabilities.get(source_model.model, False)
                    and _source_model_can_websocket(source, source_model, raw)
                )
                upstream = replace(upstream, prefer_websockets=pool_prefers_ws)
            models.append(upstream)
    # Stable sort: callers keep the first entry per slug, so the first source still wins a duplicate.
    models.sort(key=lambda model: model.slug.casefold())
    return [replace(model, priority=SOURCE_MODEL_PRIORITY_BASE + index) for index, model in enumerate(models)]


def _resolve_source_model_reasoning(
    operator_raw: Mapping[str, JsonValue],
    base_model: UpstreamModel | None,
) -> tuple[bool, tuple[ReasoningLevel, ...], str | None, bool]:
    """Resolve ``(enabled, levels, default_level, supports_summaries)`` once for
    catalog serialization, chat sanitization, and Responses effort restoration.
    """
    explicit_supports_reasoning = operator_raw.get("supports_reasoning")
    if explicit_supports_reasoning is False:
        return False, (), None, False
    if explicit_supports_reasoning is True:
        reasoning_enabled = True
    else:
        reasoning_enabled = base_model is not None and (
            bool(base_model.supported_reasoning_levels) or base_model.supports_reasoning_summaries
        )
    if not reasoning_enabled:
        return False, (), None, False

    if "supported_reasoning_levels" in operator_raw:
        reasoning_levels = _reasoning_levels_from_metadata(operator_raw)
    elif base_model is not None:
        reasoning_levels = base_model.supported_reasoning_levels
    else:
        reasoning_levels = ()

    if "default_reasoning_level" in operator_raw:
        default_reasoning_level = _default_reasoning_level_from_metadata(operator_raw, reasoning_levels)
    elif base_model is not None and isinstance(base_model.default_reasoning_level, str):
        normalized_base_default = base_model.default_reasoning_level.strip().lower()
        default_reasoning_level = (
            normalized_base_default
            if any(level.effort == normalized_base_default for level in reasoning_levels)
            else None
        )
    else:
        default_reasoning_level = None

    if "supports_reasoning_summaries" in operator_raw:
        supports_reasoning_summaries = operator_raw.get("supports_reasoning_summaries") is True
    elif base_model is not None:
        supports_reasoning_summaries = base_model.supports_reasoning_summaries
    else:
        supports_reasoning_summaries = False

    return True, reasoning_levels, default_reasoning_level, supports_reasoning_summaries


def _policy_tool_types(operator_raw: Mapping[str, JsonValue], key: str) -> frozenset[str]:
    """Return normalized Responses tool policy entries from ``enabled_tool_types`` or ``disabled_tool_types``."""
    raw_list = operator_raw.get(key)
    if not is_json_list(raw_list):
        return frozenset()
    parsed: set[str] = set()
    for item in raw_list:
        if not isinstance(item, str):
            continue
        normalized = item.strip().lower()
        if normalized in _WEB_SEARCH_TOOL_TYPES:
            parsed.add("web_search")
        elif normalized in {"namespace", "custom"}:
            parsed.add(normalized)
    return frozenset(parsed)


def _merge_effective_metadata(
    operator_raw: Mapping[str, JsonValue],
    base_model: UpstreamModel | None,
    *,
    reasoning_enabled: bool,
) -> dict[str, JsonValue]:
    raw = dict(operator_raw)
    # Operator-side request override and routing control keys are applied
    # server-side only; they must never reach client-visible catalog payloads
    # built from UpstreamModel.raw.
    raw.pop("source_request_overrides", None)
    raw.pop("upstream_model", None)
    raw.pop("block_subagents", None)
    raw.pop("disabled_tool_types", None)
    raw.pop("enabled_tool_types", None)
    raw.pop("inherit_tool_types", None)

    experimental_was_inherited = "experimental_supported_tools" not in operator_raw
    disabled_tools = _policy_tool_types(operator_raw, "disabled_tool_types")
    enabled_tools = _policy_tool_types(operator_raw, "enabled_tool_types") - disabled_tools
    inherit_tools = _policy_tool_types(operator_raw, "inherit_tool_types") - disabled_tools - enabled_tools
    operator_grants_web_search = operator_raw.get("supports_search_tool") is True
    operator_disables_search_tool = operator_raw.get("supports_search_tool") is False
    operator_grants_custom = operator_raw.get("tool_mode") == "code_mode_only"
    operator_multi_agent = operator_raw.get("multi_agent_version")
    operator_grants_namespace = isinstance(operator_multi_agent, str) and bool(operator_multi_agent.strip())

    suppress_web_search = "web_search" in disabled_tools and not operator_grants_web_search
    suppress_custom = "custom" in disabled_tools and not operator_grants_custom
    suppress_namespace = "namespace" in disabled_tools and not operator_grants_namespace

    # Apply explicit custom-tool grant against operator metadata BEFORE registry
    # inheritance so an inherited ``apply_patch_tool_type`` (such as ``null`` or
    # ``"function"``) cannot shadow an explicit operator grant.
    if "custom" in enabled_tools and not suppress_custom and "apply_patch_tool_type" not in operator_raw:
        raw["apply_patch_tool_type"] = "freeform"

    if base_model is not None:
        inheritable_keys = (
            _INHERITED_CODEX_RAW_KEYS | _INHERITED_REASONING_RAW_KEYS
            if reasoning_enabled
            else _INHERITED_CODEX_RAW_KEYS
        )
        for key in inheritable_keys:
            if key in raw or key not in base_model.raw:
                continue
            value = base_model.raw[key]
            if suppress_web_search and key in {"supports_search_tool", "web_search_tool_type"}:
                continue
            if suppress_custom and (
                (key == "tool_mode" and value == "code_mode_only")
                or (key == "apply_patch_tool_type" and value == "freeform")
            ):
                continue
            if suppress_namespace and key in {"multi_agent_version", "multi_agent_reasoning_effort"}:
                continue
            raw[key] = copy.deepcopy(value)

        # When a row retains an explicit experimental_supported_tools list (e.g.
        # legacy editor metadata) and resets a specific tool back to Auto via
        # inherit_tool_types, inherit only that tool's experimental declarations
        # from base_model without pulling in unrelated inherited tools.
        if inherit_tools and not experimental_was_inherited:
            base_exp = base_model.raw.get("experimental_supported_tools")
            if is_json_list(base_exp):
                inherit_candidates: list[str] = []
                for item in base_exp:
                    if not isinstance(item, str):
                        continue
                    normalized = item.strip().lower()
                    if (
                        (
                            "web_search" in inherit_tools
                            and not suppress_web_search
                            and normalized in _WEB_SEARCH_TOOL_TYPES
                        )
                        or ("custom" in inherit_tools and not suppress_custom and normalized == "custom")
                        or ("namespace" in inherit_tools and not suppress_namespace and normalized == "namespace")
                    ):
                        inherit_candidates.append(item)
                if inherit_candidates:
                    existing_exp = raw.get("experimental_supported_tools")
                    merged_exp_inherit: list[JsonValue] = list(existing_exp) if is_json_list(existing_exp) else []
                    for item in inherit_candidates:
                        if item not in merged_exp_inherit:
                            merged_exp_inherit.append(item)
                    raw["experimental_supported_tools"] = merged_exp_inherit

    if enabled_tools:
        add_experimental = [
            tool
            for tool in ("namespace", "web_search")
            if tool in enabled_tools
            and not ((tool == "namespace" and suppress_namespace) or (tool == "web_search" and suppress_web_search))
        ]
        if add_experimental:
            existing_exp = raw.get("experimental_supported_tools")
            merged_exp: list[JsonValue] = list(existing_exp) if is_json_list(existing_exp) else []
            for tool in add_experimental:
                if tool not in merged_exp:
                    merged_exp.append(tool)
            raw["experimental_supported_tools"] = merged_exp

    if (
        suppress_web_search
        or suppress_custom
        or suppress_namespace
        or (operator_disables_search_tool and experimental_was_inherited)
    ):
        if suppress_web_search:
            raw["supports_search_tool"] = False
            raw.pop("web_search_tool_type", None)
        if suppress_custom and raw.get("apply_patch_tool_type") == "freeform":
            raw.pop("apply_patch_tool_type", None)
        experimental = raw.get("experimental_supported_tools")
        if is_json_list(experimental):
            blocked_experimental: set[str] = set()
            if suppress_web_search:
                # Suppress inherited tool_search too when web_search is opted out,
                # while preserving an operator-explicit tool_search entry.
                blocked_experimental |= _SEARCH_TOOL_TYPES if experimental_was_inherited else _WEB_SEARCH_TOOL_TYPES
            elif operator_disables_search_tool and experimental_was_inherited:
                # Explicit supports_search_tool=false suppresses an inherited
                # tool_search declaration while keeping unrelated web-search tools
                # and preserving any operator-explicit experimental tool_search grant.
                blocked_experimental.add("tool_search")
            if suppress_custom:
                blocked_experimental.add("custom")
            if suppress_namespace:
                blocked_experimental.add("namespace")
            raw["experimental_supported_tools"] = [
                item
                for item in experimental
                if not (isinstance(item, str) and item.strip().lower() in blocked_experimental)
            ]
    return raw


def _to_upstream_model(
    source: ModelSource,
    source_model: ModelSourceModel,
    *,
    metadata_models: Mapping[str, UpstreamModel] | None = None,
) -> UpstreamModel:
    operator_raw = _raw_metadata(source_model)
    registry_models = _registry_metadata_lookup(metadata_models)
    base_model = _resolve_registry_base_model(source_model, operator_raw, registry_models)

    (
        reasoning_enabled,
        reasoning_levels,
        default_reasoning_level,
        supports_reasoning_summaries,
    ) = _resolve_source_model_reasoning(operator_raw, base_model)
    raw = _merge_effective_metadata(operator_raw, base_model, reasoning_enabled=reasoning_enabled)

    base_context_window = (
        base_model.context_window if base_model is not None and _is_positive_int(base_model.context_window) else None
    )
    raw_context_window = operator_raw.get("context_window")
    if _is_positive_int(source_model.context_window) and source_model.context_window is not None:
        operator_context_window: int | None = int(source_model.context_window)
    elif _is_positive_int(raw_context_window) and isinstance(raw_context_window, int):
        operator_context_window = int(raw_context_window)
    else:
        operator_context_window = None
    raw_max_context_window = operator_raw.get("max_context_window")
    operator_max_context_window = (
        int(raw_max_context_window)
        if _is_positive_int(raw_max_context_window) and isinstance(raw_max_context_window, int)
        else None
    )
    has_operator_context_window = operator_context_window is not None
    if operator_context_window is not None:
        context_window = operator_context_window
    else:
        default_window = base_context_window or DEFAULT_SOURCE_CONTEXT_WINDOW
        context_window = (
            min(default_window, operator_max_context_window)
            if operator_max_context_window is not None
            else default_window
        )
    operator_clamped_lower = bool(
        has_operator_context_window and base_context_window is not None and context_window < base_context_window
    )

    base_max_context_window = base_model.raw.get("max_context_window") if base_model is not None else None
    if "max_context_window" not in raw:
        if not operator_clamped_lower and _is_positive_int(base_max_context_window):
            assert isinstance(base_max_context_window, int)
            raw["max_context_window"] = max(base_max_context_window, context_window)
        else:
            raw["max_context_window"] = context_window

    effective_max_window = raw.get("max_context_window")
    window_ceiling = (
        effective_max_window
        if _is_positive_int(effective_max_window) and isinstance(effective_max_window, int)
        else context_window
    )
    base_window_ceiling = (
        base_max_context_window
        if _is_positive_int(base_max_context_window) and isinstance(base_max_context_window, int)
        else base_context_window
    )
    operator_clamped_max_lower = bool(
        operator_max_context_window is not None
        and base_window_ceiling is not None
        and window_ceiling < base_window_ceiling
    )

    auto_compact_token_limit_inherited = False
    if (
        "auto_compact_token_limit" not in raw
        and base_model is not None
        and "auto_compact_token_limit" in base_model.raw
    ):
        base_auto_compact = base_model.raw["auto_compact_token_limit"]
        if not (
            (operator_clamped_lower or operator_clamped_max_lower)
            and _is_positive_int(base_auto_compact)
            and isinstance(base_auto_compact, int)
            and base_auto_compact > window_ceiling
        ):
            raw["auto_compact_token_limit"] = copy.deepcopy(base_auto_compact)
            auto_compact_token_limit_inherited = True

    raw.setdefault("visibility", "list")
    raw.setdefault("shell_type", "shell_command")
    raw.setdefault("truncation_policy", {"mode": "tokens", "limit": 10_000})
    raw.setdefault("include_skills_usage_instructions", False)
    raw.setdefault("supports_image_detail_original", False)
    raw.setdefault("supports_search_tool", False)
    raw.setdefault("use_responses_lite", False)
    raw.setdefault("experimental_supported_tools", [])
    if source_model.max_output_tokens is not None:
        raw["max_output_tokens"] = source_model.max_output_tokens
    raw["supports_streaming"] = source_model.supports_streaming
    # source_kind/source_id stay on the UpstreamModel fields only: raw is
    # copied into client-visible payloads (codex models "extra"), and internal
    # source identifiers must not leak to proxy clients.
    raw["model_provider"] = "codex-lb"

    # ``base_instructions`` is a first-class Codex catalog field rather than
    # an ``extra`` entry. Preserve explicit operator values, inherit the
    # matched registry model's instructions when omitted, and fall back to "".
    if "base_instructions" in operator_raw:
        raw_instructions = operator_raw.get("base_instructions")
        base_instructions = raw_instructions if isinstance(raw_instructions, str) else ""
    elif base_model is not None and isinstance(base_model.base_instructions, str):
        base_instructions = base_model.base_instructions
    else:
        base_instructions = ""

    input_modalities = ("text", "image") if source_model.supports_vision else ("text",)
    display_name = source_model.display_name or source_model.model

    if "support_verbosity" in operator_raw:
        support_verbosity = operator_raw.get("support_verbosity") is True
    elif base_model is not None:
        support_verbosity = base_model.support_verbosity
    else:
        support_verbosity = False

    if not support_verbosity:
        default_verbosity: str | None = None
    elif "default_verbosity" in operator_raw:
        default_verbosity_raw = operator_raw.get("default_verbosity")
        default_verbosity = (
            default_verbosity_raw.strip()
            if isinstance(default_verbosity_raw, str) and default_verbosity_raw.strip() in _CODEX_VERBOSITY_LEVELS
            else None
        )
    elif (
        base_model is not None
        and isinstance(base_model.default_verbosity, str)
        and base_model.default_verbosity.strip()
    ):
        default_verbosity = base_model.default_verbosity.strip()
    else:
        default_verbosity = None

    prefer_websockets = bool(
        operator_raw.get("prefer_websockets") is True
        and _source_model_can_websocket(source, source_model, operator_raw)
    )
    return UpstreamModel(
        slug=source_model.model,
        display_name=display_name,
        description=display_name,
        context_window=context_window,
        input_modalities=input_modalities,
        supported_reasoning_levels=reasoning_levels,
        default_reasoning_level=default_reasoning_level,
        supports_reasoning_summaries=supports_reasoning_summaries,
        support_verbosity=support_verbosity,
        default_verbosity=default_verbosity,
        prefer_websockets=prefer_websockets,
        supports_parallel_tool_calls=source_model.supports_tools,
        supported_in_api=True,
        minimal_client_version=None,
        priority=0,
        available_in_plans=frozenset(),
        base_instructions=base_instructions,
        source_kind=source.kind,
        source_id=source.id,
        raw=raw,
        auto_compact_token_limit_inherited=auto_compact_token_limit_inherited,
        max_context_window_explicit=operator_max_context_window is not None,
    )


def _reasoning_levels_from_metadata(raw: dict[str, JsonValue]) -> tuple[ReasoningLevel, ...]:
    """Reasoning efforts advertised for a source model.

    Source catalogs have no first-class reasoning schema, so operators declare
    the efforts their backend accepts under ``supported_reasoning_levels`` in
    ``raw_metadata_json``. Both shapes are accepted::

        ["low", "high", "max"]
        [{"effort": "low", "description": "Low reasoning effort"}]

    Efforts are normalized (trimmed and lowercased) and deduplicated.
    Validation is on shape, not on membership of a fixed vocabulary: backends
    disagree on which efforts exist (GLM exposes ``none``, Model Studio
    includes it, others stop at ``low``/``high``/``max``), so an enum here
    would silently drop efforts a provider really accepts. Malformed entries --
    a non-string, a mapping without a string ``effort``, an empty slug -- are
    ignored, keeping the previous no-reasoning default for models that never
    opted in.
    """
    declared = raw.get("supported_reasoning_levels")
    if not is_json_list(declared):
        return ()
    levels: list[ReasoningLevel] = []
    seen: set[str] = set()
    for item in declared:
        if isinstance(item, str):
            effort = item
            description = f"{item.strip().lower()} reasoning effort"
        elif is_json_mapping(item):
            effort_value = item.get("effort")
            if not isinstance(effort_value, str):
                continue
            effort = effort_value
            description_value = item.get("description")
            description = (
                description_value
                if isinstance(description_value, str)
                else f"{effort.strip().lower()} reasoning effort"
            )
        else:
            continue
        effort = effort.strip().lower()
        if not effort or effort in seen:
            continue
        seen.add(effort)
        levels.append(ReasoningLevel(effort=effort, description=description))
    return tuple(levels)


def _default_reasoning_level_from_metadata(
    raw: dict[str, JsonValue],
    levels: tuple[ReasoningLevel, ...],
) -> str | None:
    """Operator-declared default effort, restricted to the advertised levels."""
    declared = raw.get("default_reasoning_level")
    if not isinstance(declared, str):
        return None
    normalized = declared.strip().lower()
    if not any(level.effort == normalized for level in levels):
        return None
    return normalized


def _enabled_source_model(source: ModelSource, model: str) -> ModelSourceModel | None:
    return next(
        (candidate for candidate in source.models if candidate.model == model and candidate.is_enabled),
        None,
    )


def source_model_reasoning_levels(
    source: ModelSource,
    model: str,
    *,
    metadata_models: Mapping[str, UpstreamModel] | None = None,
) -> tuple[ReasoningLevel, ...]:
    """Effective reasoning efforts for an enabled source model.

    Uses the exact same reasoning resolution as ``_to_upstream_model`` so the
    catalog, chat sanitizer, and effort restore can never disagree.
    """
    entry = _enabled_source_model(source, model)
    if entry is None:
        return ()
    operator_raw = _raw_metadata(entry)
    base_model = _resolve_registry_base_model(entry, operator_raw, _registry_metadata_lookup(metadata_models))
    _, levels, _, _ = _resolve_source_model_reasoning(operator_raw, base_model)
    return levels


def source_model_supports_reasoning(
    source: ModelSource,
    model: str,
    *,
    metadata_models: Mapping[str, UpstreamModel] | None = None,
) -> bool:
    """Whether reasoning is enabled for an enabled source model.

    Uses the exact same reasoning resolution as ``_to_upstream_model``:
    explicit ``"supports_reasoning": false`` disables reasoning everywhere,
    explicit ``true`` enables it, and an absent flag inherits from a matched
    registry model (or stays ``False`` for unmatched custom models).
    """
    entry = _enabled_source_model(source, model)
    if entry is None:
        return False
    operator_raw = _raw_metadata(entry)
    base_model = _resolve_registry_base_model(entry, operator_raw, _registry_metadata_lookup(metadata_models))
    enabled, _, _, _ = _resolve_source_model_reasoning(operator_raw, base_model)
    return enabled


def source_model_upstream_id(source: ModelSource, model: str) -> str:
    """Resolve one source-local mapping after selection; never resolve recursively."""
    entry = next((item for item in source.models if item.model == model and item.is_enabled), None)
    if entry is None:
        return model
    upstream = _raw_metadata(entry).get("upstream_model")
    return upstream.strip() if isinstance(upstream, str) and upstream.strip() else model


def source_model_blocks_subagents(source: ModelSource, model: str) -> bool:
    """Whether the operator blocked Codex sub-agents (``spawn_agent``) on this source model.

    Opt-in via ``"block_subagents": true`` in ``raw_metadata_json``; like
    ``source_request_overrides`` it is proxy policy and never reaches catalogs.
    """
    entry = _enabled_source_model(source, model)
    return entry is not None and _raw_metadata(entry).get("block_subagents") is True


def source_model_request_overrides(source: ModelSource, model: str) -> dict[str, JsonValue]:
    """Operator-configured request overrides for a source model.

    Overrides live under ``"source_request_overrides"`` in
    ``raw_metadata_json`` and are applied server-side when forwarding; they are
    stripped from the client-visible catalog metadata (see
    ``_to_upstream_model``).
    """
    entry = next(
        (candidate for candidate in source.models if candidate.model == model and candidate.is_enabled),
        None,
    )
    if entry is None:
        return {}
    value = _raw_metadata(entry).get("source_request_overrides")
    if not is_json_mapping(value):
        return {}
    return dict(value)


def source_model_supported_tool_types(
    source: ModelSource,
    model: str,
    *,
    metadata_models: Mapping[str, UpstreamModel] | None = None,
) -> frozenset[str]:
    """Non-function Responses tool types the source model supports.

    Evaluates the same merged operator + registry-inherited metadata as
    ``_to_upstream_model`` so tools advertised in the catalog are not silently
    stripped during request shaping, while still honoring explicit operator
    restrictions in ``raw_metadata_json``.
    """
    entry = _enabled_source_model(source, model)
    if entry is None:
        return frozenset()
    operator_raw = _raw_metadata(entry)
    base_model = _resolve_registry_base_model(entry, operator_raw, _registry_metadata_lookup(metadata_models))
    reasoning_enabled, _, _, _ = _resolve_source_model_reasoning(operator_raw, base_model)
    raw = _merge_effective_metadata(operator_raw, base_model, reasoning_enabled=reasoning_enabled)
    supported: set[str] = set()
    if raw.get("supports_search_tool") is True:
        supported |= _SEARCH_TOOL_TYPES
    experimental = raw.get("experimental_supported_tools")
    if is_json_list(experimental):
        for item in experimental:
            if isinstance(item, str):
                supported.add(item)
                supported.add(normalize_tool_type(item))
    if raw.get("tool_mode") == "code_mode_only" or raw.get("apply_patch_tool_type") == "freeform":
        supported.add("custom")
    multi_agent_version = raw.get("multi_agent_version")
    if isinstance(multi_agent_version, str) and multi_agent_version.strip():
        supported.add("namespace")
    return frozenset(supported)


def source_model_cost_usd(
    source: ModelSource,
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cached_input_tokens: int = 0,
) -> float | None:
    """Price usage against the source's per-model rates.

    Returns ``None`` when the source has no catalog entry for the model or
    the entry declares no pricing, so callers can fall back to their default
    cost handling. Mirrors the subscription pricing semantics: cached input
    tokens are billed at the cached rate and subtracted from billable input.
    """
    entry = next(
        (candidate for candidate in source.models if candidate.model == model and candidate.is_enabled),
        None,
    )
    if entry is None:
        return None
    if entry.input_per_1m is None and entry.cached_input_per_1m is None and entry.output_per_1m is None:
        return None
    input_rate = entry.input_per_1m or 0.0
    cached_rate = entry.cached_input_per_1m if entry.cached_input_per_1m is not None else input_rate
    output_rate = entry.output_per_1m or 0.0
    billable_input = max(0, input_tokens - cached_input_tokens)
    return (
        (billable_input / 1_000_000) * input_rate
        + (cached_input_tokens / 1_000_000) * cached_rate
        + (output_tokens / 1_000_000) * output_rate
    )


def source_model_audio_cost_usd(source: ModelSource, model: str, audio_seconds: float) -> float | None:
    """Price transcribed audio against the source model's per-minute rate.

    Returns ``None`` when the model has no ``audio_per_minute`` rate so the
    caller can fall back to token pricing (or fail closed for limited keys).
    """
    entry = next(
        (candidate for candidate in source.models if candidate.model == model and candidate.is_enabled),
        None,
    )
    if entry is None or entry.audio_per_minute is None:
        return None
    if audio_seconds <= 0:
        return 0.0
    return (audio_seconds / 60.0) * entry.audio_per_minute


def _raw_metadata(source_model: ModelSourceModel) -> dict[str, JsonValue]:
    if source_model.raw_metadata_json is None:
        return {}
    parsed = json.loads(source_model.raw_metadata_json)
    return parsed if isinstance(parsed, dict) else {}


def source_model_supports_vision(source: ModelSource, model: str) -> bool:
    """Whether the enabled ``ModelSourceModel`` entry for ``model`` declares ``supports_vision`` (#2123 WP-C1)."""

    entry = _enabled_source_model(source, model)
    return entry is not None and bool(entry.supports_vision)
