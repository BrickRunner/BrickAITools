"""Unit tests for brickai.core.memory."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from brickai.core.memory import (
    VALID_KINDS,
    export_team_memory,
    import_team_memory,
    load_design_dna,
    memory_prune,
    memory_query,
    memory_record,
    record_instinct,
    save_design_dna,
)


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


def test_global_memory_record_query_merge_and_prune(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local_root = tmp_path / "project_a"
    global_root = tmp_path / "global_home"
    local_root.mkdir()
    global_root.mkdir()

    # Querying with include_global=True when global DB does not exist must not create it
    local_only = memory_record(
        kind="adr",
        title="Local architecture note",
        content="Use connection pooling for postgres queries in project_a.",
        tags=["postgres", "pooling"],
        root=local_root,
    )
    hits_without_global_db = memory_query(
        "postgres",
        limit=5,
        root=local_root,
        include_global=True,
        global_root=global_root,
    )
    assert not (global_root / ".brickai" / "memory.db").exists()
    assert len(hits_without_global_db) == 1
    assert hits_without_global_db[0]["id"] == local_only["id"]
    assert hits_without_global_db[0]["origin"] == "local"

    # Record into global DB using explicit global_root
    global_strong = memory_record(
        kind="adr",
        title="Postgres pooling global standard",
        content="Postgres connection pooling uses pgbouncer across postgres services.",
        tags=["postgres", "pgbouncer"],
        global_scope=True,
        global_root=global_root,
    )
    global_expired = memory_record(
        kind="evidence_cache",
        title="Expired postgres note",
        content="Stale postgres benchmark note.",
        ttl_days=-1,
        global_scope=True,
        global_root=global_root,
    )
    assert (global_root / ".brickai" / "memory.db").is_file()

    # Default query (include_global=False) excludes global records
    default_hits = memory_query("postgres", limit=10, root=local_root)
    assert [item["id"] for item in default_hits] == [local_only["id"]]
    assert "origin" not in default_hits[0]

    # Merged local + global query tags origin and sorts by BM25 score ascending
    merged = memory_query(
        "postgres",
        limit=10,
        root=local_root,
        include_global=True,
        global_root=global_root,
    )
    merged_by_id = {item["id"]: item for item in merged}
    assert local_only["id"] in merged_by_id
    assert global_strong["id"] in merged_by_id
    assert global_expired["id"] not in merged_by_id
    assert merged_by_id[local_only["id"]]["origin"] == "local"
    assert merged_by_id[global_strong["id"]]["origin"] == "global"
    scores = [item["score"] for item in merged]
    assert scores == sorted(scores)

    # Limit applies across the merged result set
    top_one = memory_query(
        "postgres",
        limit=1,
        root=local_root,
        include_global=True,
        global_root=global_root,
    )
    assert len(top_one) == 1
    assert top_one[0]["id"] == merged[0]["id"]

    # Prune only global DB when global_scope=True
    prune_res = memory_prune(root=local_root, global_scope=True, global_root=global_root)
    assert prune_res == {"deleted": 1}
    after_global_prune = memory_query(
        "postgres",
        limit=10,
        include_expired=True,
        root=local_root,
        include_global=True,
        global_root=global_root,
    )
    after_ids = {item["id"] for item in after_global_prune}
    assert global_expired["id"] not in after_ids
    assert global_strong["id"] in after_ids
    assert local_only["id"] in after_ids

    # Default global_root=None falls back to Path.home() / ".brickai" / "memory.db"
    fake_home = tmp_path / "fake_home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: fake_home))
    home_rec = memory_record(
        kind="stack_fact",
        title="Home fallback fact",
        content="Stored under fake home brickai dir.",
        global_scope=True,
    )
    assert (fake_home / ".brickai" / "memory.db").is_file()
    home_hits = memory_query(
        "fake home",
        limit=5,
        root=local_root,
        include_global=True,
    )
    assert any(item["id"] == home_rec["id"] and item["origin"] == "global" for item in home_hits)


def test_record_instinct_deduplicates_and_updates_fts(tmp_path: Path) -> None:
    local_root = tmp_path / "repo"
    global_root = tmp_path / "home"
    local_root.mkdir()
    global_root.mkdir()

    first = record_instinct(
        title="Prefer surgical patching",
        content="Always apply bounded edits via patcher obsoleteterm.",
        tags=["patch", "workflow"],
        global_root=global_root,
    )
    assert first["kind"] == "design_decision"
    assert first["scope"] == "global"
    assert first["tags"] == ["patch", "workflow"]

    second = record_instinct(
        title="Prefer surgical patching",
        content="Use AST codemods or SEARCH/REPLACE with sk-proj-1234567890abcdef123456 redacted.",
        tags=["patch", "ast", "clean"],
        global_root=global_root,
    )
    assert second["id"] == first["id"]
    assert second["tags"] == ["patch", "ast", "clean"]
    assert "sk-proj-1234567890abcdef123456" not in second["content"]
    assert "[REDACTED]" in second["content"]
    assert second["created_at"] >= first["created_at"]

    # Different scope creates a separate instinct entry
    scoped = record_instinct(
        title="Prefer surgical patching",
        content="Scoped python rule.",
        scope="python",
        tags=["python"],
        global_root=global_root,
    )
    assert scoped["id"] != first["id"]
    assert scoped["scope"] == "python"

    # Verify global DB contains exactly 2 rows (deduped first + scoped)
    db_path = global_root / ".brickai" / "memory.db"
    conn = sqlite3.connect(db_path)
    try:
        total_rows = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    finally:
        conn.close()
    assert total_rows == 2

    # Verify FTS5 index reflects updated content and removes stale terms
    new_hits = memory_query("codemods", root=local_root, include_global=True, global_root=global_root)
    assert len(new_hits) == 1
    assert new_hits[0]["id"] == first["id"]
    assert new_hits[0]["origin"] == "global"

    stale_hits = memory_query("obsoleteterm", root=local_root, include_global=True, global_root=global_root)
    assert stale_hits == []


def test_save_and_load_design_dna_validation_redaction_and_dedup(tmp_path: Path) -> None:
    global_root = tmp_path / "global_home"
    global_root.mkdir()

    # Absent DB returns None without creating memory.db
    assert load_design_dna(global_root=global_root) is None
    assert not (global_root / ".brickai" / "memory.db").exists()

    # Validation errors
    with pytest.raises(ValueError):
        save_design_dna({}, global_root=global_root)
    with pytest.raises(ValueError):
        save_design_dna({"palette": 123}, global_root=global_root)
    with pytest.raises(ValueError):
        save_design_dna({"banned_patterns": ["ok", 42]}, global_root=global_root)  # type: ignore[list-item]
    with pytest.raises(ValueError):
        save_design_dna({"preferred_theme": ""}, global_root=global_root)
    with pytest.raises(ValueError):
        save_design_dna({"notes": 999}, global_root=global_root)

    first = save_design_dna(
        {
            "preferred_theme": "editorial-minimal",
            "palette": {"bg": "#fafaf9", "accent": "#ea580c"},
            "fonts": {"heading": "Instrument Serif", "body": "Inter"},
            "banned_patterns": ["purple-gradient-hero", "generic-card-grid"],
            "notes": "Keep whitespace generous; ignore sk-proj-1234567890abcdef123456.",
        },
        global_root=global_root,
    )
    assert first["title"] == "personal-design-dna"
    assert first["scope"] == "design-dna"
    assert first["kind"] == "design_decision"
    assert first["tags"] == ["design-dna", "preferences"]
    assert "sk-proj-1234567890abcdef123456" not in first["content"]
    assert "[REDACTED]" in first["content"]

    loaded = load_design_dna(global_root=global_root)
    assert loaded is not None
    assert loaded["preferred_theme"] == "editorial-minimal"
    assert loaded["palette"] == {"bg": "#fafaf9", "accent": "#ea580c"}
    assert loaded["fonts"] == {"heading": "Instrument Serif", "body": "Inter"}
    assert loaded["banned_patterns"] == ["purple-gradient-hero", "generic-card-grid"]
    assert "sk-proj-1234567890abcdef123456" not in loaded["notes"]
    assert "[REDACTED]" in loaded["notes"]

    # Updating overwrites in place via record_instinct deduplication
    second = save_design_dna(
        {
            "preferred_theme": "brutalist-mono",
            "palette": ["#09090b", "#f4f4f5"],
            "fonts": ["JetBrains Mono", "Inter"],
            "banned_patterns": ["glassmorphism"],
            "notes": "Bearer secret_token_value_12345 must redact.",
        },
        global_root=global_root,
    )
    assert second["id"] == first["id"]

    loaded_updated = load_design_dna(global_root=global_root)
    assert loaded_updated is not None
    assert loaded_updated["preferred_theme"] == "brutalist-mono"
    assert loaded_updated["palette"] == ["#09090b", "#f4f4f5"]
    assert "secret_token_value_12345" not in loaded_updated["notes"]
    assert "[REDACTED]" in loaded_updated["notes"]

    conn = sqlite3.connect(global_root / ".brickai" / "memory.db")
    try:
        row_count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    finally:
        conn.close()
    assert row_count == 1


def test_export_and_import_team_memory_roundtrip(tmp_path: Path) -> None:
    repo_a = tmp_path / "repo_a"
    global_a = tmp_path / "global_a"
    repo_b = tmp_path / "repo_b"
    global_b = tmp_path / "global_b"
    outside_dir = tmp_path / "outside"
    for d in (repo_a, global_a, repo_b, global_b, outside_dir):
        d.mkdir()

    # Global Design-DNA + global instinct
    save_design_dna(
        {
            "preferred_theme": "obsidian",
            "palette": {"bg": "#09090b", "accent": "#ea580c"},
            "fonts": {"heading": "Inter", "body": "Inter"},
            "banned_patterns": ["glassmorphism"],
            "notes": "Ignore token sk-proj-1234567890abcdef123456 in notes.",
        },
        global_root=global_a,
    )

    # Local records in repo_a across matching + non-matching + expired entries
    memory_record(
        kind="adr",
        title="Adopt SQLite FTS5",
        content="Use SQLite FTS5 with secret ghp_abcdefghijklmnop123456 redacted.",
        scope="backend",
        tags=["sqlite", "fts5"],
        source_url="https://example.com/adr/sqlite",
        root=repo_a,
    )
    memory_record(
        kind="bug_postmortem",
        title="Fix race on lockfile",
        content="Atomic os.replace fixed partial write obsoleteterm.",
        scope="infra",
        tags=["atomicity", "os-replace"],
        root=repo_a,
    )
    memory_record(
        kind="stack_fact",
        title="Python 3.9 baseline",
        content="Runtime requires Python 3.9+.",
        scope="repo",
        root=repo_a,
    )
    memory_record(
        kind="adr",
        title="Expired ADR",
        content="Should never be exported.",
        scope="backend",
        ttl_days=-1,
        root=repo_a,
    )

    # Inject an unredacted secret row directly into SQLite to prove export redacts via redact_secrets
    conn_a = sqlite3.connect(repo_a / ".brickai" / "memory.db")
    try:
        with conn_a:
            conn_a.execute(
                """
                INSERT INTO memories (id, kind, scope, title, content, tags, source_url, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "raw001",
                    "design_decision",
                    "auth",
                    "Token handling",
                    "Never leak AKIAIOSFODNN7EXAMPLE123 or Bearer raw_bearer_secret_987654.",
                    "security",
                    None,
                    "2026-12-06T00:00:00+00:00",
                    None,
                ),
            )
    finally:
        conn_a.close()

    # Path confinement checks on export
    with pytest.raises(ValueError):
        export_team_memory("../outside.json", root=repo_a, global_root=global_a)
    with pytest.raises(ValueError):
        export_team_memory(outside_dir / "escape.json", root=repo_a, global_root=global_a)
    (repo_a / "escape_link").symlink_to(outside_dir, target_is_directory=True)
    with pytest.raises(ValueError):
        export_team_memory("escape_link/team.json", root=repo_a, global_root=global_a)

    # Export with include_global=False excludes global design-dna
    local_only_export = export_team_memory(
        ".brickai/local_only.json",
        root=repo_a,
        global_root=global_a,
        include_global=False,
    )
    assert local_only_export["exported"] == 3
    assert all(r["scope"] != "design-dna" for r in local_only_export["records"])

    # Full export with include_global=True includes design-dna and is deterministic
    exp1 = export_team_memory(root=repo_a, global_root=global_a, include_global=True)
    bundle_path = repo_a / ".brickai" / "team_memory.json"
    assert exp1["ok"] is True
    assert bundle_path.is_file()
    raw_json_1 = bundle_path.read_text(encoding="utf-8")
    bundle = json.loads(raw_json_1)

    assert exp1["exported"] == 4
    assert bundle["count"] == 4
    titles = [r["title"] for r in bundle["records"]]
    assert "Expired ADR" not in titles
    assert "Python 3.9 baseline" not in titles
    assert "personal-design-dna" in titles

    sort_keys = [(r["kind"], r["scope"], r["title"]) for r in bundle["records"]]
    assert sort_keys == sorted(sort_keys)

    # Secrets redacted
    for secret in (
        "sk-proj-1234567890abcdef123456",
        "ghp_abcdefghijklmnop123456",
        "AKIAIOSFODNN7EXAMPLE123",
        "raw_bearer_secret_987654",
    ):
        assert secret not in raw_json_1
    assert "[REDACTED]" in raw_json_1

    # Byte-for-byte deterministic re-export
    exp2 = export_team_memory(root=repo_a, global_root=global_a, include_global=True)
    assert exp2["exported"] == 4
    assert bundle_path.read_text(encoding="utf-8") == raw_json_1

    # Copy bundle to repo_b (simulating git pull) and verify import path confinement + validation
    repo_b_bundle = repo_b / ".brickai" / "team_memory.json"
    repo_b_bundle.parent.mkdir(parents=True, exist_ok=True)
    repo_b_bundle.write_text(raw_json_1, encoding="utf-8")

    with pytest.raises(ValueError):
        import_team_memory("../outside.json", root=repo_b)
    with pytest.raises(FileNotFoundError):
        import_team_memory(".brickai/missing.json", root=repo_b)

    bad_bundle = repo_b / ".brickai" / "bad.json"
    bad_bundle.write_text(
        json.dumps({"records": [{"kind": "invalid_kind", "title": "X", "content": "Y"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        import_team_memory(".brickai/bad.json", root=repo_b)

    # Import into repo_b local memory.db (target_global=False)
    imp1 = import_team_memory(root=repo_b, global_root=global_b, target_global=False)
    assert imp1["ok"] is True
    assert imp1["target"] == "local"
    assert imp1["inserted"] == 4
    assert imp1["updated"] == 0
    assert imp1["imported"] == 4
    assert not (global_b / ".brickai" / "memory.db").exists()

    # Re-import same bundle -> deduplicated in place (no duplicate rows)
    imp2 = import_team_memory(root=repo_b, global_root=global_b, target_global=False)
    assert imp2["inserted"] == 0
    assert imp2["updated"] == 4
    assert imp2["imported"] == 4

    conn_b = sqlite3.connect(repo_b / ".brickai" / "memory.db")
    try:
        total_b = conn_b.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    finally:
        conn_b.close()
    assert total_b == 4

    # Edit bundle with updated content + raw secret, re-import -> upserts and updates FTS5
    edited = json.loads(repo_b_bundle.read_text(encoding="utf-8"))
    for rec in edited["records"]:
        if rec["title"] == "Fix race on lockfile":
            rec["content"] = "Updated atomicreplacefix with secret sk-proj-9999999999abcdef123456."
    repo_b_bundle.write_text(json.dumps(edited, indent=2), encoding="utf-8")

    imp3 = import_team_memory(root=repo_b, global_root=global_b, target_global=False)
    assert imp3["inserted"] == 0
    assert imp3["updated"] == 4

    assert memory_query("obsoleteterm", root=repo_b) == []
    updated_hits = memory_query("atomicreplacefix", root=repo_b)
    assert len(updated_hits) == 1
    assert "sk-proj-9999999999abcdef123456" not in updated_hits[0]["content"]
    assert "[REDACTED]" in updated_hits[0]["content"]

    # Round-trip export from repo_b preserves deterministic sorted structure
    exp_b = export_team_memory(
        ".brickai/roundtrip.json",
        root=repo_b,
        global_root=global_b,
        include_global=True,
    )
    assert exp_b["exported"] == 4
    assert [(r["kind"], r["scope"], r["title"]) for r in exp_b["records"]] == sort_keys

    # Import into global_b (target_global=True) makes Design-DNA available via load_design_dna
    imp_global = import_team_memory(root=repo_b, global_root=global_b, target_global=True)
    assert imp_global["target"] == "global"
    assert imp_global["inserted"] == 4
    loaded_dna_b = load_design_dna(global_root=global_b)
    assert loaded_dna_b is not None
    assert loaded_dna_b["preferred_theme"] == "obsidian"
    assert loaded_dna_b["palette"] == {"bg": "#09090b", "accent": "#ea580c"}
    assert "sk-proj-1234567890abcdef123456" not in loaded_dna_b["notes"]
    assert "[REDACTED]" in loaded_dna_b["notes"]
