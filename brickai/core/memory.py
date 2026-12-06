"""Local SQLite FTS5 memory store with secret redaction and TTL pruning."""

from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from brickai.core.paths import repo_root, resolve_within_root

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
    clean_scope = _redact_text(scope)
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
                    clean_scope,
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
        "scope": clean_scope,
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
    tags: list[str] | tuple[str, ...] | str | None = None,
    scope: str = "global",
    global_root: str | Path | None = None,
    *,
    root: str | Path | None = None,
    global_scope: bool = True,
    source_url: str | None = None,
    ttl_days: float | int | None = None,
) -> dict:
    """Record or deduplicate an instinct/memory entry by (title, kind, scope)."""
    if kind not in VALID_KINDS:
        raise ValueError(f"Invalid memory kind {kind!r}; expected one of {sorted(VALID_KINDS)}")

    clean_scope = _redact_text(scope)
    clean_title = _redact_text(title)
    clean_content = _redact_text(content)
    clean_tags = _normalize_tags(tags)
    tags_str = ", ".join(clean_tags)
    clean_source_url = _redact_text(source_url) if source_url else None
    now = _utc_now()
    expires_at = (
        (now + timedelta(days=float(ttl_days))).isoformat()
        if ttl_days is not None
        else None
    )
    db_path = (
        _global_db_path(global_root, create_dir=True)
        if global_scope
        else _db_path(root)
    )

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
            (clean_title, kind, clean_scope),
        ).fetchone()
        if existing is not None:
            now_iso = now.isoformat()
            with conn:
                conn.execute(
                    """
                    UPDATE memories
                    SET content = ?, tags = ?, source_url = ?, expires_at = ?, created_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_content,
                        tags_str,
                        clean_source_url,
                        expires_at,
                        now_iso,
                        existing["id"],
                    ),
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
        title=clean_title,
        content=clean_content,
        scope=clean_scope,
        tags=clean_tags,
        source_url=clean_source_url,
        ttl_days=ttl_days,
        root=root,
        global_scope=global_scope,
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


TEAM_MEMORY_SCHEMA = "brickai.team_memory.v1"


def _resolve_bundle_path(path: str | Path, root: str | Path | None) -> tuple[Path, Path]:
    if not isinstance(path, (str, Path)):
        raise ValueError("Team memory bundle path must be a str or Path.")
    raw_str = str(path)
    if not raw_str.strip() or "\x00" in raw_str:
        raise ValueError("Team memory bundle path must be non-empty and cannot contain null bytes.")
    resolved, workspace_root = resolve_within_root(path, root)
    if resolved.exists() and resolved.is_dir():
        raise ValueError(f"Team memory bundle path points to a directory: {resolved}")
    return resolved, workspace_root


def _parse_iso_datetime(value: str) -> datetime:
    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _is_expired_timestamp(expires_at: str | None, now: datetime) -> bool:
    if expires_at is None or not str(expires_at).strip():
        return False
    try:
        return _parse_iso_datetime(str(expires_at)) <= now
    except ValueError:
        return str(expires_at) <= now.isoformat()


def _normalize_kinds_arg(kinds: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    if isinstance(kinds, str):
        raise ValueError("kinds must be a tuple or list of memory kinds, not a string.")
    normalized = tuple(dict.fromkeys(str(k) for k in kinds))
    for k in normalized:
        if k not in VALID_KINDS:
            raise ValueError(f"Invalid memory kind {k!r}; expected one of {sorted(VALID_KINDS)}")
    return normalized


def _collect_export_rows(
    db_path: Path,
    kinds: tuple[str, ...],
    now: datetime,
    *,
    is_local: bool,
) -> list[tuple[dict[str, Any], bool]]:
    if not kinds or not db_path.is_file():
        return []
    placeholders = ", ".join("?" for _ in kinds)
    sql = f"""
        SELECT kind, scope, title, content, tags, source_url, created_at, expires_at
        FROM memories
        WHERE kind IN ({placeholders})
    """
    conn = _connect_db(db_path)
    try:
        rows = conn.execute(sql, list(kinds)).fetchall()
    finally:
        conn.close()

    collected: list[tuple[dict[str, Any], bool]] = []
    for row in rows:
        raw_expires = row["expires_at"]
        if _is_expired_timestamp(raw_expires, now):
            continue
        tags_raw = row["tags"] or ""
        tags_list = _normalize_tags([part.strip() for part in tags_raw.split(",") if part.strip()])
        record = {
            "kind": str(row["kind"]),
            "scope": _redact_text(str(row["scope"])),
            "title": _redact_text(str(row["title"])),
            "content": _redact_text(str(row["content"])),
            "tags": tags_list,
            "source_url": _redact_text(str(row["source_url"])) if row["source_url"] else None,
            "created_at": str(row["created_at"]),
            "expires_at": str(raw_expires) if raw_expires else None,
        }
        collected.append((record, is_local))
    return collected


def _write_json_atomic(target_path: Path, payload: dict[str, Any]) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target_path.parent,
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def export_team_memory(
    out_path: str | Path = ".brickai/team_memory.json",
    *,
    kinds: tuple[str, ...] = ("adr", "bug_postmortem", "design_decision"),
    root: str | Path | None = None,
    global_root: str | Path | None = None,
    include_global: bool = True,
) -> dict:
    """Export non-expired, secret-redacted matching memory records to a git-syncable JSON file."""
    normalized_kinds = _normalize_kinds_arg(kinds)
    resolved_out, workspace_root = _resolve_bundle_path(out_path, root)
    now = _utc_now()

    local_db = workspace_root / ".brickai" / "memory.db"
    candidates = _collect_export_rows(local_db, normalized_kinds, now, is_local=True)

    if include_global:
        global_db = _global_db_path(global_root, create_dir=False)
        if global_db.is_file() and global_db.resolve() != local_db.resolve():
            candidates.extend(
                _collect_export_rows(global_db, normalized_kinds, now, is_local=False)
            )

    deduped: dict[tuple[str, str, str], tuple[dict[str, Any], bool]] = {}
    for rec, is_local in candidates:
        key = (rec["kind"], rec["scope"], rec["title"])
        existing = deduped.get(key)
        if existing is None:
            deduped[key] = (rec, is_local)
            continue
        prev_rec, prev_local = existing
        candidate_rank = (rec["created_at"], 1 if is_local else 0)
        prev_rank = (prev_rec["created_at"], 1 if prev_local else 0)
        if candidate_rank > prev_rank:
            deduped[key] = (rec, is_local)

    records = [pair[0] for pair in deduped.values()]
    records.sort(key=lambda item: (item["kind"], item["scope"], item["title"]))

    bundle = {
        "schema": TEAM_MEMORY_SCHEMA,
        "version": 1,
        "kinds": list(normalized_kinds),
        "count": len(records),
        "records": records,
    }
    _write_json_atomic(resolved_out, bundle)

    return {
        "ok": True,
        "path": str(resolved_out),
        "kinds": list(normalized_kinds),
        "include_global": bool(include_global),
        "exported": len(records),
        "count": len(records),
        "records": records,
    }


def _validate_team_memory_entry(
    raw: Any,
    index: int,
    now: datetime,
) -> tuple[dict[str, Any] | None, bool]:
    if not isinstance(raw, dict):
        raise ValueError(f"Team memory record at index {index} must be a JSON object.")

    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in VALID_KINDS:
        raise ValueError(
            f"Invalid kind {kind!r} at record index {index}; expected one of {sorted(VALID_KINDS)}."
        )

    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"Record at index {index} must include a non-empty string 'title'.")

    content = raw.get("content")
    if not isinstance(content, str):
        raise ValueError(f"Record at index {index} must include a string 'content'.")

    scope_raw = raw.get("scope", "global")
    if scope_raw is None:
        scope_raw = "global"
    if not isinstance(scope_raw, str) or not scope_raw.strip():
        raise ValueError(f"Record at index {index} 'scope' must be a non-empty string.")

    tags_raw = raw.get("tags")
    if tags_raw is not None:
        if isinstance(tags_raw, (list, tuple)):
            if not all(isinstance(tag, str) for tag in tags_raw):
                raise ValueError(f"Record at index {index} 'tags' items must be strings.")
        elif not isinstance(tags_raw, str):
            raise ValueError(f"Record at index {index} 'tags' must be a list of strings or string.")

    source_url = raw.get("source_url")
    if source_url is not None and not isinstance(source_url, str):
        raise ValueError(f"Record at index {index} 'source_url' must be a string or null.")

    expires_raw = raw.get("expires_at")
    ttl_days: float | None = None
    if expires_raw is not None:
        if not isinstance(expires_raw, str):
            raise ValueError(f"Record at index {index} 'expires_at' must be an ISO string or null.")
        if expires_raw.strip():
            expires_dt = _parse_iso_datetime(expires_raw)
            remaining_seconds = (expires_dt - now).total_seconds()
            if remaining_seconds <= 0:
                return None, True
            ttl_days = remaining_seconds / 86400.0

    clean_scope = _redact_text(scope_raw.strip())
    clean_title = _redact_text(title.strip())
    clean_content = _redact_text(content)
    clean_tags = _normalize_tags(tags_raw)
    clean_source_url = _redact_text(source_url) if source_url else None

    return (
        {
            "kind": kind,
            "scope": clean_scope,
            "title": clean_title,
            "content": clean_content,
            "tags": clean_tags,
            "source_url": clean_source_url,
            "ttl_days": ttl_days,
        },
        False,
    )


def _memory_key_exists(db_path: Path, *, title: str, kind: str, scope: str) -> bool:
    if not db_path.is_file():
        return False
    conn = _connect_db(db_path)
    try:
        row = conn.execute(
            "SELECT 1 FROM memories WHERE title = ? AND kind = ? AND scope = ? LIMIT 1",
            (title, kind, scope),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def import_team_memory(
    in_path: str | Path = ".brickai/team_memory.json",
    *,
    root: str | Path | None = None,
    global_root: str | Path | None = None,
    target_global: bool = False,
) -> dict:
    """Safely read, validate, secret-redact, and upsert a team memory JSON bundle into memory.db."""
    resolved_in, workspace_root = _resolve_bundle_path(in_path, root)
    if not resolved_in.is_file():
        raise FileNotFoundError(f"Team memory bundle not found: {resolved_in}")

    raw_text = resolved_in.read_text(encoding="utf-8")
    bundle = json.loads(raw_text)
    if not isinstance(bundle, dict):
        raise ValueError("Team memory bundle must be a JSON object.")

    raw_records = bundle.get("records")
    if not isinstance(raw_records, list):
        raise ValueError("Team memory bundle must contain a 'records' list.")

    now = _utc_now()
    expired_skipped = 0
    deduped_entries: dict[tuple[str, str, str], dict[str, Any]] = {}
    for idx, raw_item in enumerate(raw_records):
        entry, is_expired = _validate_team_memory_entry(raw_item, idx, now)
        if is_expired or entry is None:
            expired_skipped += 1
            continue
        key = (entry["kind"], entry["scope"], entry["title"])
        deduped_entries[key] = entry

    target_db = (
        _global_db_path(global_root, create_dir=False)
        if target_global
        else workspace_root / ".brickai" / "memory.db"
    )

    inserted = 0
    updated = 0
    imported_records: list[dict[str, Any]] = []
    for entry in deduped_entries.values():
        existed = _memory_key_exists(
            target_db,
            title=entry["title"],
            kind=entry["kind"],
            scope=entry["scope"],
        )
        saved = record_instinct(
            title=entry["title"],
            content=entry["content"],
            kind=entry["kind"],
            tags=entry["tags"],
            scope=entry["scope"],
            global_root=global_root,
            root=workspace_root,
            global_scope=bool(target_global),
            source_url=entry["source_url"],
            ttl_days=entry["ttl_days"],
        )
        if existed:
            updated += 1
        else:
            inserted += 1
        imported_records.append(saved)

    return {
        "ok": True,
        "path": str(resolved_in),
        "target": "global" if target_global else "local",
        "total": len(raw_records),
        "imported": len(imported_records),
        "inserted": inserted,
        "updated": updated,
        "skipped": expired_skipped,
        "records": imported_records,
    }
