from __future__ import annotations

import json

import pytest

from app.core.openai.model_registry import MODEL_SOURCE_KIND_OPENAI_COMPATIBLE, ModelRegistry
from app.core.types import JsonValue
from app.db.models import ModelSource, ModelSourceModel
from app.modules.model_sources.catalog import (
    DEFAULT_SOURCE_CONTEXT_WINDOW,
    source_model_audio_cost_usd,
    source_model_reasoning_levels,
    source_model_request_overrides,
    source_model_supported_tool_types,
    source_model_supports_reasoning,
    source_models_to_upstream_models,
)


def _audio_source(audio_per_minute: float | None) -> ModelSource:
    return ModelSource(
        id="src_asr",
        name="ASR",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8000/v1",
        is_enabled=True,
        supports_chat_completions=False,
        supports_responses=False,
        supports_audio_transcriptions=True,
        models=[
            ModelSourceModel(
                model="whisper-large-v3",
                is_enabled=True,
                audio_per_minute=audio_per_minute,
            )
        ],
    )


def test_source_model_audio_cost_usd_bills_by_minute() -> None:
    source = _audio_source(0.006)
    # 90 seconds == 1.5 minutes @ $0.006/min == $0.009
    assert source_model_audio_cost_usd(source, "whisper-large-v3", 90.0) == pytest.approx(0.009)


def test_source_model_audio_cost_usd_none_without_rate() -> None:
    source = _audio_source(None)
    assert source_model_audio_cost_usd(source, "whisper-large-v3", 90.0) is None


def test_source_model_audio_cost_usd_zero_for_nonpositive_duration() -> None:
    source = _audio_source(0.006)
    assert source_model_audio_cost_usd(source, "whisper-large-v3", 0.0) == 0.0


def test_source_models_to_upstream_models_preserves_source_identity() -> None:
    source = ModelSource(
        id="src_local",
        name="Local vLLM",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8000/v1",
        is_enabled=True,
        supports_chat_completions=True,
        supports_responses=False,
        models=[
            ModelSourceModel(
                model="local-coder",
                display_name="Local Coder",
                context_window=32768,
                max_output_tokens=4096,
                supports_streaming=True,
                supports_tools=True,
                supports_vision=False,
                is_enabled=True,
            )
        ],
    )

    models = source_models_to_upstream_models([source])

    assert len(models) == 1
    model = models[0]
    assert model.slug == "local-coder"
    assert model.source_kind == MODEL_SOURCE_KIND_OPENAI_COMPATIBLE
    assert model.source_id == "src_local"
    assert model.context_window == 32768
    assert model.raw["max_output_tokens"] == 4096
    assert model.supports_parallel_tool_calls is True
    assert model.prefer_websockets is False


def test_source_models_to_upstream_models_defaults_missing_context_window() -> None:
    source = ModelSource(
        id="src_ollama",
        name="Ollama",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:11434/v1",
        is_enabled=True,
        supports_chat_completions=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="llama3.1:8b",
                is_enabled=True,
            )
        ],
    )

    models = source_models_to_upstream_models([source])

    assert len(models) == 1
    model = models[0]
    assert model.context_window == DEFAULT_SOURCE_CONTEXT_WINDOW
    assert model.raw["shell_type"] == "shell_command"
    assert model.raw["max_context_window"] == DEFAULT_SOURCE_CONTEXT_WINDOW
    assert model.raw["truncation_policy"] == {"mode": "tokens", "limit": 10_000}
    assert model.raw["include_skills_usage_instructions"] is False
    assert model.raw["supports_image_detail_original"] is False
    assert model.raw["supports_search_tool"] is False
    assert model.raw["use_responses_lite"] is False
    assert model.raw["experimental_supported_tools"] == []
    assert model.prefer_websockets is False


def _overrides_source(raw_metadata: dict[str, object]) -> ModelSource:
    return ModelSource(
        id="src_overrides",
        name="Overrides",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:11434/v1",
        is_enabled=True,
        supports_chat_completions=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="llama3.1:8b",
                raw_metadata_json=json.dumps(raw_metadata),
                is_enabled=True,
            )
        ],
    )


@pytest.mark.parametrize(
    ("instructions", "expected"),
    [
        (
            "Follow the source coding policy.\n  Keep 日本語 comments.\n",
            "Follow the source coding policy.\n  Keep 日本語 comments.\n",
        ),
        ("", ""),
        ("  \n", "  \n"),
        (None, ""),
        (False, ""),
        (7, ""),
        (1.5, ""),
        (["instructions"], ""),
        ({"text": "instructions"}, ""),
    ],
)
def test_source_model_catalog_preserves_string_base_instructions(instructions: JsonValue, expected: str) -> None:
    source = _overrides_source({"base_instructions": instructions})

    [model] = source_models_to_upstream_models([source])

    assert model.base_instructions == expected


def test_source_model_catalog_defaults_missing_base_instructions() -> None:
    [model] = source_models_to_upstream_models([_overrides_source({})])

    assert model.base_instructions == ""


def test_source_request_overrides_never_reach_upstream_model_raw() -> None:
    source = _overrides_source({"source_request_overrides": {"options": {"num_ctx": 32768}}})

    models = source_models_to_upstream_models([source])

    assert len(models) == 1
    assert "source_request_overrides" not in models[0].raw
    # Overrides stay available for operator-side request application.
    assert source_model_request_overrides(source, "llama3.1:8b") == {"options": {"num_ctx": 32768}}


def test_source_model_request_overrides_ignores_non_mapping_values() -> None:
    source = _overrides_source({"source_request_overrides": ["not", "a", "mapping"]})

    assert source_model_request_overrides(source, "llama3.1:8b") == {}
    assert source_model_request_overrides(source, "unknown-model") == {}


def test_source_model_supported_tool_types_defaults_to_empty() -> None:
    source = _overrides_source({})

    assert source_model_supported_tool_types(source, "llama3.1:8b") == frozenset()
    assert source_model_supported_tool_types(source, "unknown-model") == frozenset()


def test_source_model_supported_tool_types_honors_search_opt_in() -> None:
    source = _overrides_source({"supports_search_tool": True})

    supported = source_model_supported_tool_types(source, "llama3.1:8b")

    assert "web_search" in supported
    assert "web_search_preview" in supported


def test_source_model_supported_tool_types_includes_experimental_tools() -> None:
    source = _overrides_source({"experimental_supported_tools": ["custom", 42, {"type": "bad"}]})

    assert source_model_supported_tool_types(source, "llama3.1:8b") == frozenset({"custom"})


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_source_model_supported_tool_types_includes_namespace_for_multi_agent_models(version: str) -> None:
    source = _overrides_source({"multi_agent_version": version})

    assert "namespace" in source_model_supported_tool_types(source, "llama3.1:8b")


@pytest.mark.parametrize("version", [None, "", "  ", False, 2, ["v2"]])
def test_source_model_supported_tool_types_ignores_invalid_multi_agent_versions(version: object) -> None:
    source = _overrides_source({"multi_agent_version": version})

    assert "namespace" not in source_model_supported_tool_types(source, "llama3.1:8b")


def test_source_model_catalog_preserves_codex_capability_metadata() -> None:
    source = _overrides_source(
        {
            "base_instructions": "Use the source's coding policy.",
            "tool_mode": "code_mode_only",
            "multi_agent_version": "v2",
            "multi_agent_reasoning_effort": "xhigh",
            "supports_experimental_context": False,
            "supports_reasoning_effort_updates": True,
            "use_responses_lite": True,
            "experimental_supported_tools": ["custom"],
        }
    )

    [model] = source_models_to_upstream_models([source])

    assert model.base_instructions == "Use the source's coding policy."
    assert model.raw["tool_mode"] == "code_mode_only"
    assert model.raw["multi_agent_version"] == "v2"
    assert model.raw["multi_agent_reasoning_effort"] == "xhigh"
    assert model.raw["supports_experimental_context"] is False
    assert model.raw["supports_reasoning_effort_updates"] is True
    assert model.raw["use_responses_lite"] is True
    assert model.raw["experimental_supported_tools"] == ["custom"]


def test_source_models_to_upstream_models_skips_disabled_sources_and_models() -> None:
    disabled_source = ModelSource(
        id="src_disabled",
        name="Disabled",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8000/v1",
        is_enabled=False,
        models=[ModelSourceModel(model="disabled-source-model", is_enabled=True)],
    )
    enabled_source = ModelSource(
        id="src_enabled",
        name="Enabled",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8001/v1",
        is_enabled=True,
        models=[ModelSourceModel(model="disabled-model", is_enabled=False)],
    )

    assert source_models_to_upstream_models([disabled_source, enabled_source]) == []


def test_source_models_are_sorted_by_slug_with_priorities_after_subscription_models() -> None:
    first = ModelSource(
        id="src_first",
        name="First",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8000/v1",
        is_enabled=True,
        models=[
            ModelSourceModel(model="vip/b", is_enabled=True),
            ModelSourceModel(model="shared", is_enabled=True),
            ModelSourceModel(model="Hole/a", is_enabled=True),
        ],
    )
    second = ModelSource(
        id="src_second",
        name="Second",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8001/v1",
        is_enabled=True,
        models=[
            ModelSourceModel(model="Zeta/z", is_enabled=True),
            ModelSourceModel(model="shared", is_enabled=True),
            ModelSourceModel(model="http/c", is_enabled=True),
        ],
    )

    models = source_models_to_upstream_models([first, second])

    assert [(model.slug, model.source_id) for model in models] == [
        ("Hole/a", "src_first"),
        ("http/c", "src_second"),
        ("shared", "src_first"),
        ("shared", "src_second"),
        ("vip/b", "src_first"),
        ("Zeta/z", "src_second"),
    ]
    priorities = [model.priority for model in models]
    assert priorities == sorted(set(priorities))
    # Upstream priorities observed in production run 1..13.
    subscription_max = max(13, *(model.priority for model in ModelRegistry().get_models_with_fallback().values()))
    assert priorities[0] > subscription_max


def test_source_models_force_codex_lb_provider_metadata() -> None:
    source = ModelSource(
        id="src_deepseek",
        name="DeepSeek",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://api.deepseek.example/v1",
        is_enabled=True,
        models=[
            ModelSourceModel(
                model="deepseek-v4-flash",
                raw_metadata_json=json.dumps({"model_provider": "deepseek"}),
                is_enabled=True,
            )
        ],
    )

    models = source_models_to_upstream_models([source])

    assert len(models) == 1
    assert models[0].raw["model_provider"] == "codex-lb"


def _reasoning_source(raw_metadata_json: str | None) -> ModelSource:
    return ModelSource(
        id="src_reasoning",
        name="Reasoning",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8000/v1",
        is_enabled=True,
        supports_chat_completions=True,
        supports_responses=True,
        supports_audio_transcriptions=False,
        models=[
            ModelSourceModel(
                model="reasoning-model",
                is_enabled=True,
                supports_streaming=True,
                raw_metadata_json=raw_metadata_json,
            )
        ],
    )


def test_source_model_without_metadata_advertises_no_reasoning_levels() -> None:
    [model] = source_models_to_upstream_models([_reasoning_source(None)])
    assert model.supported_reasoning_levels == ()
    assert model.default_reasoning_level is None
    assert model.supports_reasoning_summaries is False


def test_source_model_reasoning_levels_accept_effort_slugs() -> None:
    raw = json.dumps(
        {
            "supports_reasoning": True,
            "supported_reasoning_levels": ["low", "medium", "high", "xhigh"],
            "default_reasoning_level": "high",
        }
    )
    [model] = source_models_to_upstream_models([_reasoning_source(raw)])
    assert [level.effort for level in model.supported_reasoning_levels] == [
        "low",
        "medium",
        "high",
        "xhigh",
    ]
    assert model.default_reasoning_level == "high"


def test_source_model_reasoning_levels_accept_objects_and_summaries() -> None:
    raw = json.dumps(
        {
            "supports_reasoning": True,
            "supported_reasoning_levels": [
                {"effort": "low", "description": "Low effort"},
                {"effort": "max", "description": "Max effort"},
            ],
            "default_reasoning_level": "max",
            "supports_reasoning_summaries": True,
        }
    )
    [model] = source_models_to_upstream_models([_reasoning_source(raw)])
    assert [(level.effort, level.description) for level in model.supported_reasoning_levels] == [
        ("low", "Low effort"),
        ("max", "Max effort"),
    ]
    assert model.default_reasoning_level == "max"
    assert model.supports_reasoning_summaries is True


def test_source_model_reasoning_levels_ignore_invalid_entries_and_defaults() -> None:
    raw = json.dumps(
        {
            "supports_reasoning": True,
            "supported_reasoning_levels": ["low", "low", {"description": "no effort key"}, 7, {"effort": "high"}],
            # Not one of the advertised efforts, so it must not be surfaced.
            "default_reasoning_level": "ultra",
        }
    )
    [model] = source_models_to_upstream_models([_reasoning_source(raw)])
    assert [level.effort for level in model.supported_reasoning_levels] == ["low", "high"]
    assert model.default_reasoning_level is None


def test_source_model_reasoning_levels_ignore_non_list_metadata() -> None:
    raw = json.dumps({"supports_reasoning": True, "supported_reasoning_levels": "high"})
    [model] = source_models_to_upstream_models([_reasoning_source(raw)])
    assert model.supported_reasoning_levels == ()


def test_source_model_reasoning_levels_are_normalized_and_deduplicated() -> None:
    """Efforts are normalized and deduplicated, but not filtered by vocabulary.

    Backends disagree on which efforts exist, so an effort this proxy has
    never heard of is still the operator's to declare; only shape is checked.
    """
    raw = json.dumps(
        {
            "supports_reasoning": True,
            "supported_reasoning_levels": [" Low ", "HIGH", "  ", "low", "provider-specific"],
            "default_reasoning_level": " HIGH ",
        }
    )
    [model] = source_models_to_upstream_models([_reasoning_source(raw)])
    assert [level.effort for level in model.supported_reasoning_levels] == [
        "low",
        "high",
        "provider-specific",
    ]
    assert model.default_reasoning_level == "high"


def test_source_model_can_declare_none_as_a_reasoning_level() -> None:
    """``none`` is a real effort on GLM and Model Studio (see #1660).

    It is also already first-class for API-key enforced efforts, so dropping
    it from source catalogs would have made the two vocabularies disagree.
    """
    raw = json.dumps(
        {
            "supports_reasoning": True,
            "supported_reasoning_levels": ["none", "high", "max"],
            "default_reasoning_level": "none",
        }
    )
    [model] = source_models_to_upstream_models([_reasoning_source(raw)])
    assert [level.effort for level in model.supported_reasoning_levels] == ["none", "high", "max"]
    assert model.default_reasoning_level == "none"


def test_source_model_default_level_outside_declared_set_is_dropped() -> None:
    raw = json.dumps(
        {"supports_reasoning": True, "supported_reasoning_levels": ["low"], "default_reasoning_level": "max"}
    )
    [model] = source_models_to_upstream_models([_reasoning_source(raw)])
    assert model.default_reasoning_level is None


def test_declared_levels_do_not_imply_the_reasoning_opt_in() -> None:
    """Levels describe *which* efforts an opted-in backend takes, not whether
    reasoning is allowed. The dashboard's Reasoning switch is the only opt-in,
    and the catalog derivation is gated on it too, so a model with the switch
    off advertises nothing rather than advertising an inert capability."""
    raw = json.dumps({"supported_reasoning_levels": ["low", "high"]})
    source = _reasoning_source(raw)
    assert source_model_supports_reasoning(source, "reasoning-model") is False
    [model] = source_models_to_upstream_models([source])
    assert model.supported_reasoning_levels == ()
    assert model.default_reasoning_level is None
    assert source_model_reasoning_levels(source, "reasoning-model") == ()


def test_declared_summaries_do_not_imply_the_reasoning_opt_in() -> None:
    """Summary support is gated by the same switch, for the same reason."""
    summaries_only = _reasoning_source(json.dumps({"supports_reasoning_summaries": True}))
    assert source_model_supports_reasoning(summaries_only, "reasoning-model") is False
    [model] = source_models_to_upstream_models([summaries_only])
    assert model.supports_reasoning_summaries is False


def test_the_reasoning_switch_gates_every_surface() -> None:
    """The Codex catalog, the chat gate and the restore must never disagree.

    They are read by different call sites, so this pins them together: with
    the switch off nothing is advertised or restorable, with it on the
    operator's declared levels reach all three.
    """
    declared = {"supported_reasoning_levels": ["low", "high"], "supports_reasoning_summaries": True}
    off = _reasoning_source(json.dumps(declared))
    on = _reasoning_source(json.dumps({"supports_reasoning": True, **declared}))

    [off_model] = source_models_to_upstream_models([off])
    assert off_model.supported_reasoning_levels == ()
    assert off_model.supports_reasoning_summaries is False
    assert source_model_supports_reasoning(off, "reasoning-model") is False
    assert source_model_reasoning_levels(off, "reasoning-model") == ()

    [on_model] = source_models_to_upstream_models([on])
    assert [level.effort for level in on_model.supported_reasoning_levels] == ["low", "high"]
    assert on_model.supports_reasoning_summaries is True
    assert source_model_supports_reasoning(on, "reasoning-model") is True
    assert [level.effort for level in source_model_reasoning_levels(on, "reasoning-model")] == ["low", "high"]


def test_no_declared_levels_keeps_the_explicit_reasoning_opt_in() -> None:
    assert source_model_supports_reasoning(_reasoning_source(None), "reasoning-model") is False
    explicit = _reasoning_source(json.dumps({"supports_reasoning": True}))
    assert source_model_supports_reasoning(explicit, "reasoning-model") is True


def test_source_model_reasoning_levels_accessor_matches_the_catalog() -> None:
    raw = json.dumps({"supports_reasoning": True, "supported_reasoning_levels": ["minimal", "low"]})
    source = _reasoning_source(raw)
    assert [level.effort for level in source_model_reasoning_levels(source, "reasoning-model")] == [
        "minimal",
        "low",
    ]
    assert source_model_reasoning_levels(source, "unknown-model") == ()


def test_declared_summaries_imply_the_chat_path_reasoning_opt_in() -> None:
    """``supports_reasoning_summaries`` is surfaced as ``supports_reasoning`` on
    /v1/models, so declaring it alone must not leave the chat path stripping."""
    summaries_only = _reasoning_source(json.dumps({"supports_reasoning": True, "supports_reasoning_summaries": True}))
    assert source_model_supports_reasoning(summaries_only, "reasoning-model") is True


def _gpt62_registry_model(slug: str, *, context_window: int = 272_000, max_context_window: int = 872_000):
    from app.core.openai.model_registry import ReasoningLevel, UpstreamModel

    return UpstreamModel(
        slug=slug,
        display_name=slug,
        description=f"{slug} model",
        context_window=context_window,
        input_modalities=("text", "image"),
        supported_reasoning_levels=(
            ReasoningLevel(effort="low", description="Fast"),
            ReasoningLevel(effort="medium", description="Balanced"),
            ReasoningLevel(effort="high", description="Deep"),
            ReasoningLevel(effort="xhigh", description="Max"),
        ),
        default_reasoning_level="low",
        supports_reasoning_summaries=True,
        support_verbosity=True,
        default_verbosity="low",
        prefer_websockets=True,
        supports_parallel_tool_calls=True,
        supported_in_api=True,
        minimal_client_version="0.150.0",
        priority=1,
        available_in_plans=frozenset({"plus", "pro"}),
        base_instructions="GPT-6.2 base instructions",
        raw={
            "slug": slug,
            "base_instructions": "GPT-6.2 base instructions",
            "model_messages": {
                "instructions_template": "System {{tools}}",
                "nested": {"deep": {"values": ["a", "b"], "flag": True}},
            },
            "tool_mode": "code_mode_only",
            "multi_agent_version": "v2",
            "multi_agent_reasoning_effort": "xhigh",
            "experimental_supported_tools": ["namespace", "code_mode"],
            "use_responses_lite": True,
            "max_context_window": max_context_window,
            "auto_compact_token_limit": int(context_window * 0.9),
            "default_reasoning_summary": "concise",
            "apply_patch_tool_type": "freeform",
            "web_search_tool_type": "text_and_image",
            "supports_search_tool": True,
            "supports_image_detail_original": True,
            "supports_reasoning_effort_updates": True,
            "supports_reasoning_summary_parameter": True,
            "comp_hash": "3000",
            "truncation_policy": {"mode": "tokens", "limit": 20_000},
            "node_repl_auto_review_required": True,
            "service_tiers": ["default", "priority"],
            "additional_speed_tiers": ["fast"],
        },
    )


def test_source_model_inherits_full_codex_metadata_by_base_slug_without_leaking_internals() -> None:
    base_astra = _gpt62_registry_model("gpt-6.2-astra", context_window=272_000, max_context_window=872_000)
    source = ModelSource(
        id="src_hole2",
        name="Hole2",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://hole2.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="hole2/gpt-6.2-astra",
                context_window=None,
                supports_streaming=True,
                supports_tools=True,
                supports_vision=True,
                raw_metadata_json=json.dumps(
                    {
                        "service_tiers": ["default", "priority"],
                        "additional_speed_tiers": ["fast"],
                        "source_request_overrides": {"temperature": 0.2},
                        "block_subagents": True,
                    }
                ),
                is_enabled=True,
            )
        ],
    )

    [model] = source_models_to_upstream_models([source], metadata_models={"gpt-6.2-astra": base_astra})

    assert model.slug == "hole2/gpt-6.2-astra"
    assert model.base_instructions == "GPT-6.2 base instructions"
    assert model.context_window == 272_000
    assert model.raw["max_context_window"] == 872_000
    assert model.raw["auto_compact_token_limit"] == 244_800
    assert model.default_reasoning_level == "low"
    assert [lvl.effort for lvl in model.supported_reasoning_levels] == ["low", "medium", "high", "xhigh"]
    assert model.supports_reasoning_summaries is True
    assert model.support_verbosity is True
    assert model.default_verbosity == "low"
    assert model.raw["model_messages"] == base_astra.raw["model_messages"]
    assert model.raw["tool_mode"] == "code_mode_only"
    assert model.raw["multi_agent_version"] == "v2"
    assert model.raw["multi_agent_reasoning_effort"] == "xhigh"
    assert model.raw["experimental_supported_tools"] == ["namespace", "code_mode"]
    assert model.raw["use_responses_lite"] is True
    assert model.raw["default_reasoning_summary"] == "concise"
    assert model.raw["apply_patch_tool_type"] == "freeform"
    assert model.raw["web_search_tool_type"] == "text_and_image"
    assert model.raw["supports_search_tool"] is True
    assert model.raw["supports_image_detail_original"] is True
    assert model.raw["supports_reasoning_effort_updates"] is True
    assert model.raw["supports_reasoning_summary_parameter"] is True
    assert model.raw["comp_hash"] == "3000"
    assert model.raw["truncation_policy"] == {"mode": "tokens", "limit": 20_000}
    assert model.raw["node_repl_auto_review_required"] is True
    assert model.raw["service_tiers"] == ["default", "priority"]
    assert model.raw["additional_speed_tiers"] == ["fast"]
    # Internal keys never leak into catalog raw metadata.
    assert "source_request_overrides" not in model.raw
    assert "upstream_model" not in model.raw
    assert "block_subagents" not in model.raw
    # Deep-copy isolation: mutating returned raw must not mutate registry entry.
    model.raw["model_messages"]["nested"]["deep"]["values"].append("mutated")
    assert base_astra.raw["model_messages"]["nested"]["deep"]["values"] == ["a", "b"]


def test_source_model_inherits_by_upstream_model_and_does_not_invent_undeclared_service_tiers() -> None:
    base_sol = _gpt62_registry_model("gpt-6.2-sol", context_window=500_000, max_context_window=872_000)
    source = ModelSource(
        id="src_vip2",
        name="VIP2",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://vip2.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/fast-sol",
                context_window=None,
                supports_streaming=True,
                raw_metadata_json=json.dumps({"upstream_model": "provider/gpt-6.2-sol"}),
                is_enabled=True,
            )
        ],
    )

    [model] = source_models_to_upstream_models([source], metadata_models={"gpt-6.2-sol": base_sol})

    assert model.context_window == 500_000
    assert model.raw["max_context_window"] == 872_000
    assert model.raw["auto_compact_token_limit"] == 450_000
    assert model.raw["tool_mode"] == "code_mode_only"
    assert model.raw["use_responses_lite"] is True
    assert "upstream_model" not in model.raw
    # Subscription fast tiers must not be auto-injected when not declared on the source model.
    assert "service_tiers" not in model.raw
    assert "additional_speed_tiers" not in model.raw


def test_source_model_operator_overrides_clamp_context_disable_reasoning_and_override_verbosity() -> None:
    base_sol = _gpt62_registry_model("gpt-6.2-sol", context_window=500_000, max_context_window=872_000)
    clamped = ModelSource(
        id="src_clamped",
        name="Clamped",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://clamped.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip2/gpt-6.2-sol",
                context_window=272_000,
                supports_streaming=True,
                raw_metadata_json=json.dumps(
                    {
                        "default_reasoning_level": "high",
                        "support_verbosity": False,
                        "base_instructions": "Operator custom prompt",
                    }
                ),
                is_enabled=True,
            )
        ],
    )

    [model] = source_models_to_upstream_models([clamped], metadata_models={"gpt-6.2-sol": base_sol})

    assert model.context_window == 272_000
    assert model.raw["max_context_window"] == 272_000
    assert "auto_compact_token_limit" not in model.raw
    assert model.default_reasoning_level == "high"
    assert model.support_verbosity is False
    assert model.default_verbosity is None
    assert model.base_instructions == "Operator custom prompt"

    no_reasoning = ModelSource(
        id="src_noreason",
        name="NoReason",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://noreason.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip1/gpt-6.2-sol",
                context_window=500_000,
                supports_streaming=True,
                raw_metadata_json=json.dumps({"supports_reasoning": False}),
                is_enabled=True,
            )
        ],
    )

    [disabled] = source_models_to_upstream_models([no_reasoning], metadata_models={"gpt-6.2-sol": base_sol})

    assert disabled.context_window == 500_000
    assert disabled.raw["max_context_window"] == 872_000
    assert disabled.supported_reasoning_levels == ()
    assert disabled.default_reasoning_level is None
    assert disabled.supports_reasoning_summaries is False
    for key in (
        "default_reasoning_summary",
        "supports_reasoning_effort_updates",
        "supports_reasoning_summary_parameter",
        "multi_agent_reasoning_effort",
    ):
        assert key not in disabled.raw


def test_source_model_prefer_websockets_reflects_capability_and_opt_out() -> None:
    from app.modules.model_sources.catalog import source_websocket_models

    base_astra = _gpt62_registry_model("gpt-6.2-astra")
    assert base_astra.prefer_websockets is True

    opt_out = ModelSource(
        id="src_opt_out",
        name="OptOut",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://optout.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="hole2/gpt-6.2-astra",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"prefer_websockets": False}),
                is_enabled=True,
            )
        ],
    )
    non_streaming = ModelSource(
        id="src_non_stream",
        name="NonStream",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://nonstream.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip1/gpt-6.2-astra",
                supports_streaming=False,
                raw_metadata_json=json.dumps({"prefer_websockets": True}),
                is_enabled=True,
            )
        ],
    )

    assert source_websocket_models([opt_out, non_streaming]) == {
        "hole2/gpt-6.2-astra": False,
        "vip1/gpt-6.2-astra": False,
    }
    models = source_models_to_upstream_models(
        [opt_out, non_streaming],
        websocket_capabilities={"hole2/gpt-6.2-astra": True, "vip1/gpt-6.2-astra": True},
        metadata_models={"gpt-6.2-astra": base_astra},
    )
    assert all(m.prefer_websockets is False for m in models)


def test_source_model_supported_tool_types_and_reasoning_accessors_match_inherited_catalog() -> None:
    base_astra = _gpt62_registry_model("gpt-6.2-astra")
    inherited = ModelSource(
        id="src_inherited",
        name="Inherited",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://inherited.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6.2-astra",
                supports_streaming=True,
                is_enabled=True,
            )
        ],
    )
    restricted = ModelSource(
        id="src_restricted",
        name="Restricted",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://restricted.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6.2-astra",
                supports_streaming=True,
                raw_metadata_json=json.dumps(
                    {
                        "supports_search_tool": False,
                        "experimental_supported_tools": [],
                        "tool_mode": None,
                        "apply_patch_tool_type": None,
                        "multi_agent_version": None,
                        "supports_reasoning": False,
                    }
                ),
                is_enabled=True,
            )
        ],
    )

    lookup = {"gpt-6.2-astra": base_astra}
    assert source_model_supported_tool_types(inherited, "vip/gpt-6.2-astra", metadata_models=lookup) == frozenset(
        {"web_search", "web_search_preview", "tool_search", "namespace", "code_mode", "custom"}
    )
    assert source_model_supports_reasoning(inherited, "vip/gpt-6.2-astra", metadata_models=lookup) is True
    assert [
        level.effort for level in source_model_reasoning_levels(inherited, "vip/gpt-6.2-astra", metadata_models=lookup)
    ] == ["low", "medium", "high", "xhigh"]

    # Explicit operator restrictions must disable both tools and reasoning across every surface.
    assert source_model_supported_tool_types(restricted, "vip/gpt-6.2-astra", metadata_models=lookup) == frozenset()
    assert source_model_supports_reasoning(restricted, "vip/gpt-6.2-astra", metadata_models=lookup) is False
    assert source_model_reasoning_levels(restricted, "vip/gpt-6.2-astra", metadata_models=lookup) == ()


def test_source_model_raw_context_window_override_clamps_max_and_omits_exceeding_inherited_compaction() -> None:
    base_astra = _gpt62_registry_model("gpt-6.2-astra", context_window=272_000, max_context_window=872_000)
    raw_clamped = ModelSource(
        id="src_raw_cw",
        name="RawCW",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://rawcw.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="hole2/gpt-6.2-astra",
                context_window=None,
                supports_streaming=True,
                raw_metadata_json=json.dumps({"context_window": 64_000}),
                is_enabled=True,
            )
        ],
    )
    [clamped] = source_models_to_upstream_models([raw_clamped], metadata_models={"gpt-6.2-astra": base_astra})
    assert clamped.context_window == 64_000
    assert clamped.raw["max_context_window"] == 64_000
    assert "auto_compact_token_limit" not in clamped.raw
    assert clamped.auto_compact_token_limit_inherited is False

    explicit_compact = ModelSource(
        id="src_raw_cw_compact",
        name="RawCWCompact",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://rawcw.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="hole2/gpt-6.2-astra",
                context_window=None,
                supports_streaming=True,
                raw_metadata_json=json.dumps({"context_window": 64_000, "auto_compact_token_limit": 50_000}),
                is_enabled=True,
            )
        ],
    )
    [with_explicit] = source_models_to_upstream_models(
        [explicit_compact], metadata_models={"gpt-6.2-astra": base_astra}
    )
    assert with_explicit.context_window == 64_000
    assert with_explicit.raw["max_context_window"] == 64_000
    assert with_explicit.raw["auto_compact_token_limit"] == 50_000
    assert with_explicit.auto_compact_token_limit_inherited is False


def test_unclamped_alias_preserves_inherited_compaction_limit_above_default_context_window() -> None:
    base_sol = _gpt62_registry_model("gpt-6.2-sol", context_window=272_000, max_context_window=872_000)
    base_sol.raw["auto_compact_token_limit"] = 300_000
    lookup = {"gpt-6.2-sol": base_sol}

    unclamped = ModelSource(
        id="src_unclamped_sol",
        name="UnclampedSol",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://unclamped.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip2/gpt-6.2-sol",
                context_window=None,
                supports_streaming=True,
                is_enabled=True,
            )
        ],
    )
    [inherited] = source_models_to_upstream_models([unclamped], metadata_models=lookup)
    assert inherited.context_window == 272_000
    assert inherited.raw["max_context_window"] == 872_000
    assert inherited.raw["auto_compact_token_limit"] == 300_000
    assert inherited.auto_compact_token_limit_inherited is True

    max_clamped = ModelSource(
        id="src_max_clamped_sol",
        name="MaxClampedSol",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://maxclamped.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip2/gpt-6.2-sol",
                context_window=None,
                supports_streaming=True,
                raw_metadata_json=json.dumps({"max_context_window": 272_000}),
                is_enabled=True,
            )
        ],
    )
    [clamped_max] = source_models_to_upstream_models([max_clamped], metadata_models=lookup)
    assert clamped_max.context_window == 272_000
    assert clamped_max.raw["max_context_window"] == 272_000
    assert "auto_compact_token_limit" not in clamped_max.raw
    assert clamped_max.auto_compact_token_limit_inherited is False


def test_editor_produced_disabled_tool_types_suppress_inheritance_forwarding_and_never_leak() -> None:
    base_astra = _gpt62_registry_model("gpt-6.2-astra")
    base_astra.raw["experimental_supported_tools"] = ["namespace", "web_search", "code_mode", "custom"]
    lookup = {"gpt-6.2-astra": base_astra}

    # Exact payload produced by mergeToolTypeMetadata when unchecking Web search on
    # {"experimental_supported_tools": ["web_search"]}.
    web_search_disabled = ModelSource(
        id="src_no_web_search",
        name="NoWebSearch",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://noweb.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6.2-astra",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"disabled_tool_types": ["web_search"]}),
                is_enabled=True,
            )
        ],
    )
    [no_web_model] = source_models_to_upstream_models([web_search_disabled], metadata_models=lookup)
    assert "disabled_tool_types" not in no_web_model.raw
    assert no_web_model.raw["supports_search_tool"] is False
    assert "web_search_tool_type" not in no_web_model.raw
    assert "web_search" not in no_web_model.raw["experimental_supported_tools"]
    assert no_web_model.raw["tool_mode"] == "code_mode_only"
    assert no_web_model.raw["multi_agent_version"] == "v2"
    no_web_tools = source_model_supported_tool_types(web_search_disabled, "vip/gpt-6.2-astra", metadata_models=lookup)
    assert "web_search" not in no_web_tools
    assert "web_search_preview" not in no_web_tools
    assert "custom" in no_web_tools
    assert "namespace" in no_web_tools

    all_disabled = ModelSource(
        id="src_no_tools",
        name="NoTools",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://notools.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6.2-astra",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"disabled_tool_types": ["web_search", "custom", "namespace"]}),
                is_enabled=True,
            )
        ],
    )
    [no_tools_model] = source_models_to_upstream_models([all_disabled], metadata_models=lookup)
    assert "disabled_tool_types" not in no_tools_model.raw
    assert no_tools_model.raw["supports_search_tool"] is False
    assert "tool_mode" not in no_tools_model.raw
    assert "apply_patch_tool_type" not in no_tools_model.raw
    assert "multi_agent_version" not in no_tools_model.raw
    assert "multi_agent_reasoning_effort" not in no_tools_model.raw
    assert no_tools_model.raw["experimental_supported_tools"] == ["code_mode"]
    assert source_model_supported_tool_types(all_disabled, "vip/gpt-6.2-astra", metadata_models=lookup) == frozenset(
        {"code_mode"}
    )


def test_explicit_max_context_window_below_registry_default_caps_inherited_default_and_compaction() -> None:
    base_luna = _gpt62_registry_model("gpt-6-luna", context_window=272_000, max_context_window=872_000)
    base_luna.raw["auto_compact_token_limit"] = 244_800
    lookup = {"gpt-6-luna": base_luna}

    capped_source = ModelSource(
        id="src_capped_max",
        name="CappedMax",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://capped.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-luna",
                context_window=None,
                supports_streaming=True,
                raw_metadata_json=json.dumps({"max_context_window": 128_000}),
                is_enabled=True,
            )
        ],
    )
    [capped] = source_models_to_upstream_models([capped_source], metadata_models=lookup)
    assert capped.context_window == 128_000
    assert capped.raw["max_context_window"] == 128_000
    assert "auto_compact_token_limit" not in capped.raw
    assert capped.auto_compact_token_limit_inherited is False


def test_editor_explicit_empty_list_and_enabled_tool_types_preserve_unrelated_experimental_tools() -> None:
    base_luna = _gpt62_registry_model("gpt-6-luna")
    base_luna.raw["experimental_supported_tools"] = ["send_user_message_async", "clock"]
    lookup = {"gpt-6-luna": base_luna}

    # Transition 1: explicit empty experimental_supported_tools preserved when enabling custom.
    explicit_empty_plus_custom = ModelSource(
        id="src_empty_custom",
        name="EmptyCustom",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://empty-custom.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps(
                    {
                        "experimental_supported_tools": [],
                        "apply_patch_tool_type": "freeform",
                    }
                ),
                is_enabled=True,
            )
        ],
    )
    [empty_custom_model] = source_models_to_upstream_models([explicit_empty_plus_custom], metadata_models=lookup)
    assert empty_custom_model.raw["experimental_supported_tools"] == []
    assert empty_custom_model.raw["apply_patch_tool_type"] == "freeform"
    empty_custom_tools = source_model_supported_tool_types(
        explicit_empty_plus_custom, "vip/gpt-6-luna", metadata_models=lookup
    )
    assert "send_user_message_async" not in empty_custom_tools
    assert "clock" not in empty_custom_tools
    assert "custom" in empty_custom_tools

    # Transition 2: additive enabled_tool_types on an inheriting row keeps inherited experimental tools
    # without leaking enabled_tool_types into the catalog.
    additive_web = ModelSource(
        id="src_additive_web",
        name="AdditiveWeb",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://additive-web.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"enabled_tool_types": ["web_search"]}),
                is_enabled=True,
            )
        ],
    )
    [additive_model] = source_models_to_upstream_models([additive_web], metadata_models=lookup)
    assert "enabled_tool_types" not in additive_model.raw
    assert additive_model.raw["experimental_supported_tools"] == [
        "send_user_message_async",
        "clock",
        "web_search",
    ]
    additive_tools = source_model_supported_tool_types(additive_web, "vip/gpt-6-luna", metadata_models=lookup)
    assert {"send_user_message_async", "clock", "web_search", "tool_search"} <= additive_tools


def test_web_search_opt_out_suppresses_inherited_tool_search_but_keeps_operator_explicit_tool_search() -> None:
    base_model = _gpt62_registry_model("gpt-6-luna")
    base_model.raw["supports_search_tool"] = True
    base_model.raw["experimental_supported_tools"] = ["tool_search", "clock", "web_search"]
    lookup = {"gpt-6-luna": base_model}

    # 1. disabled_tool_types=["web_search"] suppresses inherited tool_search, web_search, and supports_search_tool.
    inherited_opt_out = ModelSource(
        id="src_optout_inherited_ts",
        name="OptOutInheritedTS",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://optout-ts.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"disabled_tool_types": ["web_search"]}),
                is_enabled=True,
            )
        ],
    )
    [inherited_model] = source_models_to_upstream_models([inherited_opt_out], metadata_models=lookup)
    assert inherited_model.raw["supports_search_tool"] is False
    assert inherited_model.raw["experimental_supported_tools"] == ["clock"]
    assert "tool_search" not in source_model_supported_tool_types(
        inherited_opt_out, "vip/gpt-6-luna", metadata_models=lookup
    )

    # 2. Explicit supports_search_tool=False suppresses inherited tool_search while keeping web_search & clock.
    flag_opt_out = ModelSource(
        id="src_flag_optout_ts",
        name="FlagOptOutTS",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://flag-optout-ts.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"supports_search_tool": False}),
                is_enabled=True,
            )
        ],
    )
    [flag_model] = source_models_to_upstream_models([flag_opt_out], metadata_models=lookup)
    assert flag_model.raw["supports_search_tool"] is False
    assert flag_model.raw["experimental_supported_tools"] == ["clock", "web_search"]
    flag_tools = source_model_supported_tool_types(flag_opt_out, "vip/gpt-6-luna", metadata_models=lookup)
    assert "tool_search" not in flag_tools
    assert {"clock", "web_search"} <= flag_tools

    # 3. Operator-explicit tool_search in experimental_supported_tools survives BOTH opt-out forms.
    for raw_meta in (
        {"experimental_supported_tools": ["tool_search", "web_search", "clock"], "disabled_tool_types": ["web_search"]},
        {"experimental_supported_tools": ["tool_search", "clock"], "supports_search_tool": False},
    ):
        explicit_ts = ModelSource(
            id="src_optout_explicit_ts",
            name="OptOutExplicitTS",
            kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
            base_url="https://optout-explicit-ts.invalid/v1",
            is_enabled=True,
            supports_responses=True,
            models=[
                ModelSourceModel(
                    model="vip/gpt-6-luna",
                    supports_streaming=True,
                    raw_metadata_json=json.dumps(raw_meta),
                    is_enabled=True,
                )
            ],
        )
        [explicit_model] = source_models_to_upstream_models([explicit_ts], metadata_models=lookup)
        assert explicit_model.raw["supports_search_tool"] is False
        assert explicit_model.raw["experimental_supported_tools"] == ["tool_search", "clock"]
        explicit_tools = source_model_supported_tool_types(explicit_ts, "vip/gpt-6-luna", metadata_models=lookup)
        assert "tool_search" in explicit_tools
        assert "web_search" not in explicit_tools


def test_source_model_supported_tool_types_canonicalizes_legacy_web_search_preview_preserving_raw() -> None:
    source = ModelSource(
        id="src_legacy_preview",
        name="LegacyPreview",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://legacy-preview.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="custom/legacy-search",
                supports_streaming=True,
                raw_metadata_json=json.dumps(
                    {
                        "supports_search_tool": False,
                        "experimental_supported_tools": ["web_search_preview"],
                    }
                ),
                is_enabled=True,
            )
        ],
    )
    [upstream] = source_models_to_upstream_models([source], metadata_models={})
    # Raw catalog metadata is preserved verbatim.
    assert upstream.raw["experimental_supported_tools"] == ["web_search_preview"]
    # Effective forwarding set recognizes both canonical web_search and legacy web_search_preview.
    supported = source_model_supported_tool_types(source, "custom/legacy-search", metadata_models={})
    assert {"web_search", "web_search_preview"} <= supported


def test_legacy_list_reset_to_auto_via_inherit_tool_types_follows_registry_without_pulling_unrelated() -> None:
    base_with_web = _gpt62_registry_model("gpt-6-luna")
    base_with_web.raw["supports_search_tool"] = False
    base_with_web.raw["experimental_supported_tools"] = ["web_search", "send_user_message_async"]

    base_without_web = _gpt62_registry_model("gpt-6-luna")
    base_without_web.raw["supports_search_tool"] = False
    base_without_web.raw["experimental_supported_tools"] = ["send_user_message_async"]

    # Exact payload produced by Reset to Auto on {"experimental_supported_tools": ["web_search", "clock"]}.
    reset_source = ModelSource(
        id="src_legacy_reset",
        name="LegacyReset",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://legacy-reset.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps(
                    {
                        "experimental_supported_tools": ["clock"],
                        "inherit_tool_types": ["web_search"],
                    }
                ),
                is_enabled=True,
            )
        ],
    )
    [with_web_model] = source_models_to_upstream_models([reset_source], metadata_models={"gpt-6-luna": base_with_web})
    assert "inherit_tool_types" not in with_web_model.raw
    assert with_web_model.raw["experimental_supported_tools"] == ["clock", "web_search"]
    with_web_tools = source_model_supported_tool_types(
        reset_source, "vip/gpt-6-luna", metadata_models={"gpt-6-luna": base_with_web}
    )
    assert "web_search" in with_web_tools
    assert "clock" in with_web_tools
    assert "send_user_message_async" not in with_web_tools

    [without_web_model] = source_models_to_upstream_models(
        [reset_source], metadata_models={"gpt-6-luna": base_without_web}
    )
    assert without_web_model.raw["experimental_supported_tools"] == ["clock"]
    without_web_tools = source_model_supported_tool_types(
        reset_source, "vip/gpt-6-luna", metadata_models={"gpt-6-luna": base_without_web}
    )
    assert "web_search" not in without_web_tools
    assert "clock" in without_web_tools


@pytest.mark.parametrize("registry_patch_type", ["absent", None, "function"])
def test_enabled_tool_types_custom_overrides_inherited_apply_patch_tool_type(registry_patch_type: object) -> None:
    base_model = _gpt62_registry_model("gpt-6-custom")
    base_model.raw.pop("tool_mode", None)
    if registry_patch_type == "absent":
        base_model.raw.pop("apply_patch_tool_type", None)
    else:
        base_model.raw["apply_patch_tool_type"] = registry_patch_type
    lookup = {"gpt-6-custom": base_model}

    custom_granted = ModelSource(
        id="src_custom_grant",
        name="CustomGrant",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://custom-grant.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-custom",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"enabled_tool_types": ["custom"]}),
                is_enabled=True,
            )
        ],
    )
    [resolved] = source_models_to_upstream_models([custom_granted], metadata_models=lookup)
    assert "enabled_tool_types" not in resolved.raw
    assert resolved.raw["apply_patch_tool_type"] == "freeform"
    assert "custom" in source_model_supported_tool_types(custom_granted, "vip/gpt-6-custom", metadata_models=lookup)


def test_new_row_seeded_empty_experimental_list_matches_existing_row_forwarding_policy() -> None:
    # Registry granting web_search ONLY through experimental_supported_tools (supports_search_tool=False).
    list_only_base = _gpt62_registry_model("gpt-6-list-only")
    list_only_base.raw["supports_search_tool"] = False
    list_only_base.raw.pop("tool_mode", None)
    list_only_base.raw.pop("apply_patch_tool_type", None)
    list_only_base.raw.pop("multi_agent_version", None)
    list_only_base.raw["experimental_supported_tools"] = ["web_search", "send_user_message_async"]

    # Registry granting tools via independent fields (supports_search_tool, tool_mode, multi_agent_version).
    independent_base = _gpt62_registry_model("gpt-6-luna")
    independent_base.raw["experimental_supported_tools"] = ["send_user_message_async", "clock"]

    source = ModelSource(
        id="src_seeded_pair",
        name="SeededPair",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://seeded.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-list-only",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"experimental_supported_tools": ["tool_search", "clock"]}),
                is_enabled=True,
            ),
            # Exact payload written by ModelSourceEditDialog when adding an unmatched new alias
            # to a source whose existing models unanimously declare ["tool_search", "clock"].
            ModelSourceModel(
                model="vip2/gpt-6-list-only",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"experimental_supported_tools": ["tool_search", "clock"]}),
                is_enabled=True,
            ),
            ModelSourceModel(
                model="vip2/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"experimental_supported_tools": ["tool_search", "clock"]}),
                is_enabled=True,
            ),
        ],
    )
    lookup = {"gpt-6-list-only": list_only_base, "gpt-6-luna": independent_base}

    # Both existing and newly added alias drop list-only web_search AND keep tool_search + clock.
    for slug in ("vip/gpt-6-list-only", "vip2/gpt-6-list-only"):
        tools = source_model_supported_tool_types(source, slug, metadata_models=lookup)
        assert "web_search" not in tools
        assert {"tool_search", "clock"} <= tools
    [_, _, luna_entry] = source_models_to_upstream_models([source], metadata_models=lookup)
    assert luna_entry.raw["experimental_supported_tools"] == ["tool_search", "clock"]
    # Neither became a blanket disable: independent registry fields on gpt-6-luna still forward.
    luna_tools = source_model_supported_tool_types(source, "vip2/gpt-6-luna", metadata_models=lookup)
    assert {"web_search", "tool_search", "clock", "custom", "namespace"} <= luna_tools
    assert "send_user_message_async" not in luna_tools


def test_dashboard_only_explicit_experimental_list_omits_extra_registry_tools_on_original_and_new_alias() -> None:
    base = _gpt62_registry_model("gpt-6-luna")
    base.raw["supports_search_tool"] = False
    base.raw.pop("tool_mode", None)
    base.raw.pop("apply_patch_tool_type", None)
    base.raw.pop("multi_agent_version", None)
    base.raw["experimental_supported_tools"] = ["tool_search"]
    lookup = {"gpt-6-luna": base}

    source = ModelSource(
        id="src_dashboard_only_list",
        name="DashboardOnlyList",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="https://dashboard-only.invalid/v1",
        is_enabled=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="vip/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps({"experimental_supported_tools": ["namespace", "custom", "web_search"]}),
                is_enabled=True,
            ),
            # Exact payload written by ModelSourceEditDialog when adding an unmatched new alias
            # to a source whose existing model declares ["namespace", "custom", "web_search"].
            ModelSourceModel(
                model="vip2/gpt-6-luna",
                supports_streaming=True,
                raw_metadata_json=json.dumps(
                    {
                        "experimental_supported_tools": ["namespace", "web_search"],
                        "apply_patch_tool_type": "freeform",
                    }
                ),
                is_enabled=True,
            ),
        ],
    )
    entries = source_models_to_upstream_models([source], metadata_models=lookup)
    assert [entry.slug for entry in entries] == ["vip/gpt-6-luna", "vip2/gpt-6-luna"]
    for entry in entries:
        assert "tool_search" not in entry.raw["experimental_supported_tools"]
        tools = source_model_supported_tool_types(source, entry.slug, metadata_models=lookup)
        assert {"namespace", "custom", "web_search"} <= tools
        assert "tool_search" not in tools


@pytest.mark.parametrize(
    ("raw_metadata", "expected_support", "expected_default"),
    [
        ({"support_verbosity": True, "default_verbosity": "low"}, True, "low"),
        ({"support_verbosity": True, "default_verbosity": " medium "}, True, "medium"),
        ({"support_verbosity": True, "default_verbosity": "high"}, True, "high"),
        # Codex parses default_verbosity as its low|medium|high enum; anything else
        # would make the client reject the whole catalog.
        ({"support_verbosity": True, "default_verbosity": "xhigh"}, True, None),
        ({"support_verbosity": True, "default_verbosity": "HIGH"}, True, None),
        ({"support_verbosity": True, "default_verbosity": "  "}, True, None),
        ({"support_verbosity": True, "default_verbosity": 123}, True, None),
        ({"support_verbosity": False, "default_verbosity": "low"}, False, None),
        ({"support_verbosity": "true", "default_verbosity": "low"}, False, None),
        ({"support_verbosity": 1, "default_verbosity": "low"}, False, None),
    ],
)
def test_source_model_operator_verbosity_publishes_only_codex_valid_default(
    raw_metadata: dict[str, object],
    expected_support: bool,
    expected_default: str | None,
) -> None:
    [model] = source_models_to_upstream_models([_overrides_source(raw_metadata)])

    assert model.support_verbosity is expected_support
    assert model.default_verbosity == expected_default
