"""Local SQLite FTS5 memory store with secret redaction and TTL pruning."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from brickai.core.paths import repo_root

VALID_KINDS = {
    "adr",
    "bug_postmortem",
    "stack_fact",
    "evidence_cache",
    "design_decision",
}

_FALLBACK_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
    re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._-]{16,}\b"),
    re.compile(r"(?i)\b((?:api[_-]?key|secret|token|password)\s*[:=]\s*)['\"]?[^\s'\";]{6,}['\"]?"),
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    scope TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    tags TEXT NOT NULL,
    source_url TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    title,
    content,
    tags,
    content='memories',
    content_rowid='rowid'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, title, content, tags)
    VALUES (new.rowid, new.title, new.content, new.tags);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, title, content, tags)
    VALUES ('delete', old.rowid, old.title, old.content, old.tags);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, title, content, tags)
    VALUES ('delete', old.rowid, old.title, old.content, old.tags);
    INSERT INTO memories_fts(rowid, title, content, tags)
    VALUES (new.rowid, new.title, new.content, new.tags);
END;
"""


def _redact_text(text: str) -> str:
    try:
        from brickai.core.policy_guard import redact_secrets  # type: ignore[import-not-found]

        return redact_secrets(text)
    except ImportError:
        redacted = text
        for idx, pattern in enumerate(_FALLBACK_SECRET_PATTERNS):
            if idx >= 5:
                redacted = pattern.sub(r"\1[REDACTED]", redacted)
            else:
                redacted = pattern.sub("[REDACTED]", redacted)
        return redacted


def _db_path(root: str | Path | None = None) -> Path:
    root_path = Path(root).resolve() if root is not None else repo_root()
    brickai_dir = root_path / ".brickai"
    brickai_dir.mkdir(parents=True, exist_ok=True)
    return brickai_dir / "memory.db"


def _global_db_path(
    global_root: str | Path | None = None,
    *,
    create_dir: bool = False,
) -> Path:
    base = (
        Path(global_root).expanduser().resolve()
        if global_root is not None
        else Path.home()
    )
    brickai_dir = base / ".brickai"
    if create_dir:
        brickai_dir.mkdir(parents=True, exist_ok=True)
    return brickai_dir / "memory.db"


def _connect_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA_SQL)
    return conn


def _connect(root: str | Path | None = None) -> sqlite3.Connection:
    return _connect_db(_db_path(root))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_tags(tags: list[str] | tuple[str, ...] | str | None) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        items = [part.strip() for part in tags.split(",")]
    else:
        items = [str(part).strip() for part in tags]
    return [_redact_text(item) for item in items if item]


def _sanitize_fts_query(query: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9_.-]+", query)
    if not tokens:
        return ""
    quoted = ['"' + tok.replace('"', '""') + '"' for tok in tokens]
    return " ".join(quoted)


def _row_to_dict(row: sqlite3.Row, score: float | None = None) -> dict:
    tags_raw = row["tags"] or ""
    tags_list = [t.strip() for t in tags_raw.split(",") if t.strip()]
    item = {
        "id": row["id"],
        "kind": row["kind"],
        "scope": row["scope"],
        "title": row["title"],
        "content": row["content"],
        "tags": tags_list,
        "source_url": row["source_url"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
    }
    if score is not None:
        item["score"] = score
    return item


def memory_record(
    kind: str,
    title: str,
    content: str,
    scope: str = "global",
    tags: list[str] | tuple[str, ...] | str | None = None,
    source_url: str | None = None,
    ttl_days: float | int | None = None,
    root: str | Path | None = None,
    global_scope: bool = False,
    global_root: str | Path | None = None,
) -> dict:
    """Record a memory entry with secret redaction and optional TTL."""
    if kind not in VALID_KINDS:
        raise ValueError(f"Invalid memory kind {kind!r}; expected one of {sorted(VALID_KINDS)}")

    now = _utc_now()
    expires_at = (
        (now + timedelta(days=float(ttl_days))).isoformat()
        if ttl_days is not None
        else None
    )
    record_id = uuid.uuid4().hex[:16]
    clean_title = _redact_text(title)
    clean_content = _redact_text(content)
    clean_tags = _normalize_tags(tags)
    tags_str = ", ".join(clean_tags)
    clean_source_url = _redact_text(source_url) if source_url else None
    created_at = now.isoformat()

    db_path = (
        _global_db_path(global_root, create_dir=True)
        if global_scope
        else _db_path(root)
    )
    conn = _connect_db(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO memories (
                    id, kind, scope, title, content, tags, source_url, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    kind,
                    scope,
                    clean_title,
                    clean_content,
                    tags_str,
                    clean_source_url,
                    created_at,
                    expires_at,
                ),
            )
    finally:
        conn.close()

    return {
        "id": record_id,
        "kind": kind,
        "scope": scope,
        "title": clean_title,
        "content": clean_content,
        "tags": clean_tags,
        "source_url": clean_source_url,
        "created_at": created_at,
        "expires_at": expires_at,
    }


def record_instinct(
    title: str,
    content: str,
    kind: str = "design_decision",
    tags: list[str] | None = None,
    scope: str = "global",
    global_root: str | Path | None = None,
) -> dict:
    """Record or deduplicate a global instinct by (title, kind, scope) in the global DB."""
    if kind not in VALID_KINDS:
        raise ValueError(f"Invalid memory kind {kind!r}; expected one of {sorted(VALID_KINDS)}")

    clean_title = _redact_text(title)
    clean_content = _redact_text(content)
    clean_tags = _normalize_tags(tags)
    tags_str = ", ".join(clean_tags)
    db_path = _global_db_path(global_root, create_dir=True)

    conn = _connect_db(db_path)
    try:
        existing = conn.execute(
            """
            SELECT id
            FROM memories
            WHERE title = ? AND kind = ? AND scope = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (clean_title, kind, scope),
        ).fetchone()
        if existing is not None:
            now_iso = _utc_now().isoformat()
            with conn:
                conn.execute(
                    """
                    UPDATE memories
                    SET content = ?, tags = ?, created_at = ?
                    WHERE id = ?
                    """,
                    (clean_content, tags_str, now_iso, existing["id"]),
                )
            updated_row = conn.execute(
                "SELECT * FROM memories WHERE id = ?",
                (existing["id"],),
            ).fetchone()
            assert updated_row is not None
            return _row_to_dict(updated_row)
    finally:
        conn.close()

    return memory_record(
        kind=kind,
        title=title,
        content=content,
        scope=scope,
        tags=tags,
        global_scope=True,
        global_root=global_root,
    )


def _query_db(
    db_path: Path,
    fts_query: str,
    *,
    kind: str | None,
    limit: int,
    include_expired: bool,
    now_iso: str,
    origin: str | None = None,
) -> list[dict]:
    where_clauses = ["memories_fts MATCH ?"]
    params: list[object] = [fts_query]

    if kind is not None:
        where_clauses.append("m.kind = ?")
        params.append(kind)
    if not include_expired:
        where_clauses.append("(m.expires_at IS NULL OR m.expires_at > ?)")
        params.append(now_iso)

    params.append(int(limit))
    sql = f"""
        SELECT m.*, bm25(memories_fts) AS bm25_score
        FROM memories_fts
        JOIN memories AS m ON m.rowid = memories_fts.rowid
        WHERE {' AND '.join(where_clauses)}
        ORDER BY bm25_score ASC, m.created_at DESC
        LIMIT ?
    """

    conn = _connect_db(db_path)
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    results = [_row_to_dict(row, score=float(row["bm25_score"])) for row in rows]
    if origin is not None:
        for item in results:
            item["origin"] = origin
    return results


def memory_query(
    query: str,
    kind: str | None = None,
    limit: int = 5,
    include_expired: bool = False,
    root: str | Path | None = None,
    include_global: bool = False,
    global_root: str | Path | None = None,
) -> list[dict]:
    """Query memories using sanitized FTS5 BM25 ranking."""
    if kind is not None and kind not in VALID_KINDS:
        raise ValueError(f"Invalid memory kind {kind!r}; expected one of {sorted(VALID_KINDS)}")
    if limit <= 0:
        return []

    fts_query = _sanitize_fts_query(query)
    if not fts_query:
        return []

    now_iso = _utc_now().isoformat()
    local_path = _db_path(root)
    if not include_global:
        return _query_db(
            local_path,
            fts_query,
            kind=kind,
            limit=limit,
            include_expired=include_expired,
            now_iso=now_iso,
        )

    local_results = _query_db(
        local_path,
        fts_query,
        kind=kind,
        limit=limit,
        include_expired=include_expired,
        now_iso=now_iso,
        origin="local",
    )
    global_path = _global_db_path(global_root, create_dir=False)
    if not global_path.is_file() or global_path.resolve() == local_path.resolve():
        return local_results

    global_results = _query_db(
        global_path,
        fts_query,
        kind=kind,
        limit=limit,
        include_expired=include_expired,
        now_iso=now_iso,
        origin="global",
    )
    merged = local_results + global_results
    merged.sort(key=lambda item: item["created_at"], reverse=True)
    merged.sort(key=lambda item: float(item["score"]))
    return merged[:limit]


def memory_prune(
    root: str | Path | None = None,
    global_scope: bool = False,
    global_root: str | Path | None = None,
) -> dict:
    """Remove expired memory entries and VACUUM the SQLite database."""
    now_iso = _utc_now().isoformat()
    if global_scope:
        db_path = _global_db_path(global_root, create_dir=False)
        if not db_path.is_file():
            return {"deleted": 0}
    else:
        db_path = _db_path(root)

    conn = _connect_db(db_path)
    try:
        with conn:
            cursor = conn.execute(
                "DELETE FROM memories WHERE expires_at IS NOT NULL AND expires_at <= ?",
                (now_iso,),
            )
            deleted = cursor.rowcount
        conn.execute("VACUUM")
    finally:
        conn.close()

    return {"deleted": deleted}


DESIGN_DNA_TITLE = "personal-design-dna"
DESIGN_DNA_SCOPE = "design-dna"
DESIGN_DNA_TAGS: tuple[str, ...] = ("design-dna", "preferences")
_DNA_SENSITIVE_KEY_RE = re.compile(
    r"(?i)^(?:api[_-]?key|secret|password|passwd|pwd|access[_-]?token|"
    r"auth[_-]?token|refresh[_-]?token|private[_-]?key)$"
)


def _sanitize_dna_value(value: Any, *, key_hint: str | None = None) -> Any:
    if isinstance(value, str):
        if key_hint is not None and _DNA_SENSITIVE_KEY_RE.fullmatch(key_hint):
            return "[REDACTED]"
        return _redact_text(value)
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Design-DNA float values must be finite.")
        return value
    if isinstance(value, (list, tuple)):
        return [_sanitize_dna_value(item) for item in value]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if not isinstance(k, str) or not k.strip():
                raise ValueError("Design-DNA mapping keys must be non-empty strings.")
            clean_key = _redact_text(k)
            cleaned[clean_key] = _sanitize_dna_value(v, key_hint=k)
        return cleaned
    raise ValueError(f"Unsupported value type {type(value).__name__!r} in Design-DNA profile.")


def _validate_design_dna_profile(profile: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(profile, dict) or not profile:
        raise ValueError("Design-DNA profile must be a non-empty dictionary.")

    if "preferred_theme" in profile and profile["preferred_theme"] is not None:
        theme = profile["preferred_theme"]
        if not isinstance(theme, str) or not theme.strip():
            raise ValueError("Design-DNA 'preferred_theme' must be a non-empty string.")

    if "palette" in profile and profile["palette"] is not None:
        palette = profile["palette"]
        if not isinstance(palette, (dict, list, str)):
            raise ValueError("Design-DNA 'palette' must be a dict, list, or string.")

    if "fonts" in profile and profile["fonts"] is not None:
        fonts = profile["fonts"]
        if not isinstance(fonts, (dict, list, str)):
            raise ValueError("Design-DNA 'fonts' must be a dict, list, or string.")

    if "banned_patterns" in profile and profile["banned_patterns"] is not None:
        banned = profile["banned_patterns"]
        if isinstance(banned, (list, tuple)):
            if not all(isinstance(item, str) for item in banned):
                raise ValueError("Design-DNA 'banned_patterns' items must be strings.")
        elif not isinstance(banned, str):
            raise ValueError("Design-DNA 'banned_patterns' must be a list of strings or string.")

    if "notes" in profile and profile["notes"] is not None:
        if not isinstance(profile["notes"], str):
            raise ValueError("Design-DNA 'notes' must be a string.")

    sanitized = _sanitize_dna_value(profile)
    assert isinstance(sanitized, dict)
    return sanitized


def save_design_dna(
    profile: dict[str, Any],
    *,
    global_root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate, redact secrets from, and store personal Design-DNA in the global memory DB."""
    clean_profile = _validate_design_dna_profile(profile)
    record = record_instinct(
        title=DESIGN_DNA_TITLE,
        content=json.dumps(clean_profile, allow_nan=False),
        kind="design_decision",
        tags=list(DESIGN_DNA_TAGS),
        scope=DESIGN_DNA_SCOPE,
        global_root=global_root,
    )
    result = dict(record)
    try:
        stored_profile = json.loads(record["content"])
        if isinstance(stored_profile, dict):
            result["profile"] = stored_profile
        else:
            result["profile"] = clean_profile
    except (TypeError, json.JSONDecodeError):
        result["profile"] = clean_profile
    return result


def load_design_dna(*, global_root: str | Path | None = None) -> dict[str, Any] | None:
    """Load personal Design-DNA from the global memory DB, or return None if absent."""
    db_path = _global_db_path(global_root, create_dir=False)
    if not db_path.is_file():
        return None

    now_iso = _utc_now().isoformat()
    conn = _connect_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT content
            FROM memories
            WHERE title = ? AND scope = ?
              AND (expires_at IS NULL OR expires_at > ?)
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (DESIGN_DNA_TITLE, DESIGN_DNA_SCOPE, now_iso),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return None

    try:
        parsed = json.loads(row["content"])
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(parsed, dict):
        return None
    return parsed
