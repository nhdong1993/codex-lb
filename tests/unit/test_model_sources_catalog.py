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


@pytest.mark.parametrize(
    ("raw_metadata", "expected_support", "expected_default"),
    [
        ({}, False, None),
        ({"support_verbosity": True, "default_verbosity": "low"}, True, "low"),
        ({"support_verbosity": True, "default_verbosity": " medium "}, True, "medium"),
        ({"support_verbosity": True, "default_verbosity": "high"}, True, "high"),
        # Codex parses default_verbosity as its low|medium|high enum; anything else
        # would make the client reject the whole catalog.
        ({"support_verbosity": True, "default_verbosity": "xhigh"}, True, None),
        ({"support_verbosity": True, "default_verbosity": "HIGH"}, True, None),
        ({"support_verbosity": True, "default_verbosity": None}, True, None),
        ({"support_verbosity": True, "default_verbosity": "  "}, True, None),
        ({"support_verbosity": True, "default_verbosity": 123}, True, None),
        ({"support_verbosity": False, "default_verbosity": "low"}, False, None),
        ({"default_verbosity": "low"}, False, None),
        ({"support_verbosity": "true", "default_verbosity": "low"}, False, None),
        ({"support_verbosity": 1, "default_verbosity": "low"}, False, None),
        ({"prefer_websockets": True}, False, None),
        ({"prefer_websockets": False}, False, None),
        ({"prefer_websockets": "true"}, False, None),
    ],
)
def test_source_model_catalog_verbosity_and_websocket_metadata(
    raw_metadata: dict[str, object],
    expected_support: bool,
    expected_default: str | None,
) -> None:
    [model] = source_models_to_upstream_models([_overrides_source(raw_metadata)])

    assert model.support_verbosity is expected_support
    assert model.default_verbosity == expected_default
    # Source models are served over HTTP only, so they never prefer websockets.
    assert model.prefer_websockets is False


def test_source_model_gpt62_metadata_preserved_end_to_end_in_codex_entry() -> None:
    from app.modules.proxy.api import _to_codex_model_entry

    gpt62_raw: dict[str, JsonValue] = {
        "base_instructions": "You are Codex, an agent based on GPT-6.",
        "model_messages": {
            "instructions_template": "{{ base_instructions }}",
            "multi_agent": {"version": "v2"},
        },
        "tool_mode": "code_mode_only",
        "multi_agent_version": "v2",
        "multi_agent_reasoning_effort": "xhigh",
        "experimental_supported_tools": [
            "request_user_input_async",
            "send_message_to_user_async",
            "clock",
            "literature_search_query",
            "multi_agent_v2_in_code_mode",
        ],
        "use_responses_lite": True,
        "max_context_window": 872_000,
        "auto_compact_token_limit": 244_800,
        "supports_reasoning": True,
        "supported_reasoning_levels": [
            {"effort": "low", "description": "Fast responses with lighter reasoning"},
            {"effort": "medium", "description": "Balances speed and reasoning depth"},
            {"effort": "high", "description": "Greater reasoning depth"},
            {"effort": "xhigh", "description": "Extra high reasoning depth"},
            {"effort": "max", "description": "Maximum reasoning depth"},
            {"effort": "ultra", "description": "Maximum reasoning with delegation"},
        ],
        "default_reasoning_level": "low",
        "supports_reasoning_summaries": True,
        "default_reasoning_summary": "none",
        "support_verbosity": True,
        "default_verbosity": "low",
        "prefer_websockets": True,
        "apply_patch_tool_type": "freeform",
        "web_search_tool_type": "text_and_image",
        "supports_search_tool": True,
        "supports_image_detail_original": True,
        "supports_reasoning_effort_updates": True,
        "supports_reasoning_summary_parameter": True,
        "comp_hash": "3000",
        "truncation_policy": {"mode": "tokens", "limit": 10_000},
        "node_repl_auto_review_required": True,
    }
    source = ModelSource(
        id="src_gpt62",
        name="GPT-6.2 Source",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8000/v1",
        is_enabled=True,
        supports_chat_completions=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="hole2/gpt-6.2-astra",
                display_name="Hole2 · GPT-6.2-Astra",
                context_window=272_000,
                supports_streaming=True,
                supports_tools=True,
                supports_vision=True,
                raw_metadata_json=json.dumps(gpt62_raw),
                is_enabled=True,
            )
        ],
    )

    [upstream] = source_models_to_upstream_models([source])
    assert upstream.base_instructions == gpt62_raw["base_instructions"]
    assert upstream.context_window == 272_000
    assert upstream.support_verbosity is True
    assert upstream.default_verbosity == "low"
    assert upstream.prefer_websockets is False
    assert upstream.default_reasoning_level == "low"
    assert upstream.supports_reasoning_summaries is True
    assert [lvl.effort for lvl in upstream.supported_reasoning_levels] == [
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
        "ultra",
    ]

    entry = _to_codex_model_entry(upstream, context_window_overrides={})
    dumped = entry.model_dump(mode="json")

    assert dumped["slug"] == "hole2/gpt-6.2-astra"
    assert dumped["display_name"] == "Hole2 · GPT-6.2-Astra"
    assert dumped["base_instructions"] == gpt62_raw["base_instructions"]
    assert dumped["model_messages"] == gpt62_raw["model_messages"]
    assert dumped["tool_mode"] == "code_mode_only"
    assert dumped["multi_agent_version"] == "v2"
    assert dumped["multi_agent_reasoning_effort"] == "xhigh"
    assert dumped["experimental_supported_tools"] == gpt62_raw["experimental_supported_tools"]
    assert dumped["use_responses_lite"] is True
    assert dumped["context_window"] == 272_000
    assert dumped["max_context_window"] == 872_000
    assert dumped["auto_compact_token_limit"] == 244_800
    assert dumped["default_reasoning_level"] == "low"
    assert dumped["supported_reasoning_levels"] == gpt62_raw["supported_reasoning_levels"]
    assert dumped["supports_reasoning_summaries"] is True
    assert dumped["default_reasoning_summary"] == "none"
    assert dumped["support_verbosity"] is True
    assert dumped["default_verbosity"] == "low"
    assert dumped["prefer_websockets"] is False
    assert dumped["apply_patch_tool_type"] == "freeform"
    assert dumped["web_search_tool_type"] == "text_and_image"
    assert dumped["supports_search_tool"] is True
    assert dumped["supports_image_detail_original"] is True
    assert dumped["supports_reasoning_effort_updates"] is True
    assert dumped["supports_reasoning_summary_parameter"] is True
    assert dumped["comp_hash"] == "3000"
    assert dumped["truncation_policy"] == {"mode": "tokens", "limit": 10_000}
    assert dumped["node_repl_auto_review_required"] is True


def test_source_model_empty_metadata_keeps_backwards_compatible_codex_defaults() -> None:
    from app.modules.proxy.api import _to_codex_model_entry

    source = ModelSource(
        id="src_empty",
        name="Empty Metadata Source",
        kind=MODEL_SOURCE_KIND_OPENAI_COMPATIBLE,
        base_url="http://127.0.0.1:8000/v1",
        is_enabled=True,
        supports_chat_completions=True,
        supports_responses=True,
        models=[
            ModelSourceModel(
                model="plain-source-model",
                supports_streaming=True,
                supports_tools=True,
                supports_vision=False,
                is_enabled=True,
                raw_metadata_json=None,
            )
        ],
    )

    [upstream] = source_models_to_upstream_models([source])
    entry = _to_codex_model_entry(upstream, context_window_overrides={})
    dumped = entry.model_dump(mode="json")

    assert dumped["base_instructions"] == ""
    assert dumped["support_verbosity"] is False
    assert dumped["default_verbosity"] is None
    assert dumped["prefer_websockets"] is False
    assert dumped["experimental_supported_tools"] == []
    assert dumped["use_responses_lite"] is False
    assert dumped["context_window"] == DEFAULT_SOURCE_CONTEXT_WINDOW
    assert dumped["max_context_window"] == DEFAULT_SOURCE_CONTEXT_WINDOW
    assert dumped["default_reasoning_level"] is None
    assert dumped["supported_reasoning_levels"] == []
    assert dumped["supports_reasoning_summaries"] is False
