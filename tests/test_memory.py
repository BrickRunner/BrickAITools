"""Unit tests for brickai.core.memory."""

from __future__ import annotations

from pathlib import Path

import pytest

from brickai.core.memory import VALID_KINDS, memory_prune, memory_query, memory_record


def test_memory_record_redacts_secrets_and_creates_db(tmp_path: Path) -> None:
    rec = memory_record(
        kind="adr",
        title="Use API key sk-proj-1234567890abcdef123456",
        content="Token ghp_abcdefghijklmnop123456 and Bearer secret_token_value_12345 should not persist.",
        scope="repo",
        tags=["auth", "security"],
        source_url="https://example.com/adr/1",
        root=tmp_path,
    )

    assert (tmp_path / ".brickai" / "memory.db").is_file()
    assert rec["kind"] == "adr"
    assert "sk-proj-1234567890abcdef123456" not in rec["title"]
    assert "ghp_abcdefghijklmnop123456" not in rec["content"]
    assert "secret_token_value_12345" not in rec["content"]
    assert "[REDACTED]" in rec["title"]
    assert "[REDACTED]" in rec["content"]


def test_memory_invalid_kind_raises(tmp_path: Path) -> None:
    assert "adr" in VALID_KINDS
    with pytest.raises(ValueError):
        memory_record(
            kind="unknown_kind",
            title="Bad",
            content="Invalid kind",
            root=tmp_path,
        )
    with pytest.raises(ValueError):
        memory_query("anything", kind="unknown_kind", root=tmp_path)


def test_memory_query_bm25_ranking_and_sanitization(tmp_path: Path) -> None:
    memory_record(
        kind="stack_fact",
        title="General database note",
        content="We use SQLite for local caching.",
        tags=["db"],
        root=tmp_path,
    )
    best = memory_record(
        kind="design_decision",
        title="SQLite FTS5 BM25 ranking",
        content="SQLite FTS5 with BM25 ranking powers fast local memory search.",
        tags=["sqlite", "fts5", "bm25"],
        root=tmp_path,
    )

    results = memory_query("SQLite FTS5", limit=5, root=tmp_path)
    assert len(results) >= 1
    assert results[0]["id"] == best["id"]
    assert "score" in results[0]

    # Adversarial FTS5 syntax must never raise OperationalError
    for weird_query in [
        'AND OR NOT NEAR * : ^ ( ) " \'',
        "sqlite*",
        'title:"unclosed',
        "--- +++ ??? !!!",
        "",
    ]:
        res = memory_query(weird_query, root=tmp_path)
        assert isinstance(res, list)


def test_memory_ttl_expiration_and_prune(tmp_path: Path) -> None:
    expired = memory_record(
        kind="evidence_cache",
        title="Stale cache entry",
        content="Temporary cached evidence that already expired.",
        ttl_days=-1,
        root=tmp_path,
    )
    active = memory_record(
        kind="bug_postmortem",
        title="Active postmortem entry",
        content="Permanent postmortem about race condition.",
        ttl_days=30,
        root=tmp_path,
    )

    default_hits = memory_query("entry", limit=10, root=tmp_path)
    default_ids = {item["id"] for item in default_hits}
    assert active["id"] in default_ids
    assert expired["id"] not in default_ids

    all_hits = memory_query("entry", limit=10, include_expired=True, root=tmp_path)
    all_ids = {item["id"] for item in all_hits}
    assert active["id"] in all_ids
    assert expired["id"] in all_ids

    prune_result = memory_prune(root=tmp_path)
    assert prune_result == {"deleted": 1}

    after_prune = memory_query("entry", limit=10, include_expired=True, root=tmp_path)
    after_ids = {item["id"] for item in after_prune}
    assert active["id"] in after_ids
    assert expired["id"] not in after_ids
