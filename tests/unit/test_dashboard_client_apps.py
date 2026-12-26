from __future__ import annotations

import pytest

from app.modules.dashboard.service import _client_apps_by_key

pytestmark = pytest.mark.unit


def test_client_apps_merge_versions_and_rank_per_key():
    counts = [
        ("a", "curl/8.0", 4),
        ("a", "codex-tui/1.0", 3),
        ("a", "codex-tui/1.1", 2),
        ("a", "opencode/1.0", 4),
        ("a", " ", 9),
        ("b", "codex-tui/1.0", 1),
        ("b", "curl/8.0", 2),
        ("c", " ", 1),
    ]
    expected = {"a": ["codex_tui", "api_client", "opencode"], "b": ["api_client", "codex_tui"]}

    assert _client_apps_by_key(counts, {}) == expected
    assert _client_apps_by_key(counts[::-1], {}) == expected


def test_apps_sharing_a_custom_tag_count_together():
    counts = [("a", "omp/1", 2), ("a", "curl/8", 3), ("a", "omp-beta/2", 2)]
    tag = "custom:sky:OMP"

    assert _client_apps_by_key(counts, {"omp": tag, "omp-beta": tag}) == {"a": [tag, "api_client"]}
