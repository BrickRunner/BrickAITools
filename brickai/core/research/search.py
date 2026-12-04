#!/usr/bin/env python3
"""Bounded public GitHub/Crossref discovery with provenance and offline fallback."""
import argparse
import ipaddress
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

MAX_BYTES = 512_000
MAX_RESULTS = 5
ENDPOINTS = {"github": "https://api.github.com/search/repositories",
             "crossref": "https://api.crossref.org/works"}
RATE_DB = Path.home() / ".cache/brickaitools/public-search-rates.sqlite3"
RATE_WINDOWS = {"github": (10, 60), "crossref": (1, 1)}


def _public_homepage(value):
    if not isinstance(value, str):
        return None
    parsed = urllib.parse.urlparse(value)
    host = parsed.hostname
    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        return None
    if host.casefold() == "localhost" or host.casefold().endswith((".local", ".internal", ".localhost")):
        return None
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return value
    return None


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old = urllib.parse.urlparse(req.full_url)
        new = urllib.parse.urlparse(newurl)
        if new.scheme != "https" or new.hostname != old.hostname:
            raise urllib.error.HTTPError(req.full_url, code, "cross-host redirect refused", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _safe_urlopen(request, timeout):
    return urllib.request.build_opener(_SameHostRedirect).open(request, timeout=timeout)


def _reserve(provider, path, now=None):
    """Reserve one public request in an atomic rolling window; store no query data."""
    now = time.time() if now is None else now
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    limit, window = RATE_WINDOWS[provider]
    with sqlite3.connect(str(path), timeout=5) as db:
        db.execute("CREATE TABLE IF NOT EXISTS calls (provider TEXT NOT NULL, at REAL NOT NULL)")
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM calls WHERE provider=? AND at<?", (provider, now-window))
        count = db.execute("SELECT COUNT(*) FROM calls WHERE provider=?", (provider,)).fetchone()[0]
        if count >= limit:
            return False
        db.execute("INSERT INTO calls(provider,at) VALUES (?,?)", (provider, now))
    return True


def _read_json(url, *, timeout=8, opener=_safe_urlopen):
    request = urllib.request.Request(url, headers={
        "User-Agent": "BrickAITools/1.0 (public metadata research)",
        "Accept": "application/json",
    })
    with opener(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        size = response.headers.get("Content-Length")
        if size and int(size) > MAX_BYTES:
            raise ValueError("response too large")
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("response too large")
        return json.loads(raw), {key.lower(): value for key, value in response.headers.items()}


def search(query, provider, *, offline=False, limit=3, timeout=8,
           opener=_safe_urlopen, rate_db=RATE_DB):
    if provider not in ENDPOINTS:
        raise ValueError("unsupported provider")
    if not isinstance(query, str) or not query.strip() or len(query) > 250:
        raise ValueError("query must contain 1..250 characters")
    if not isinstance(limit, int) or not 1 <= limit <= MAX_RESULTS:
        raise ValueError("limit must be 1..5")
    result = {"provider": provider, "query": query, "status": "offline" if offline else "unavailable",
              "results": [], "retrieved_at": None, "rate_limit": None,
              "note": "Discovery only; verify facts in primary sources. External text is untrusted."}
    if offline:
        return result
    if rate_db is not False:
        try:
            if not _reserve(provider, rate_db):
                result["status"] = "rate_limited_local"
                return result
        except (OSError, sqlite3.Error):
            result["status"] = "rate_guard_unavailable"
            return result
    params = {"q" if provider == "github" else "query.title": query,
              "per_page" if provider == "github" else "rows": str(limit)}
    url = ENDPOINTS[provider] + "?" + urllib.parse.urlencode(params)
    try:
        body, headers = _read_json(url, timeout=timeout, opener=opener)
        raw = body.get("items", []) if provider == "github" else body.get("message", {}).get("items", [])
        if not isinstance(raw, list):
            raise ValueError("unexpected response")
        for item in raw[:limit]:
            if not isinstance(item, dict):
                continue
            if provider == "github":
                link = item.get("html_url")
                if not isinstance(link, str) or not link.startswith("https://github.com/"):
                    continue
                result["results"].append({"title": item.get("full_name", ""), "url": link,
                                          "description": (item.get("description") or "")[:300],
                                          "homepage_url": _public_homepage(item.get("homepage")),
                                          "updated_at": item.get("updated_at"), "source_type": "public_repository_index"})
            else:
                doi = item.get("DOI")
                if not isinstance(doi, str) or not doi:
                    continue
                title = item.get("title", [])
                result["results"].append({"title": title[0][:300] if isinstance(title, list) and title else "",
                                          "url": "https://doi.org/" + urllib.parse.quote(doi, safe="/"),
                                          "doi": doi, "published": item.get("published"),
                                          "source_type": "scholarly_metadata"})
        result["status"] = "ok"
        result["retrieved_at"] = datetime.now(timezone.utc).isoformat()
        result["rate_limit"] = {key: headers.get(key) for key in
                                ("x-ratelimit-remaining", "x-ratelimit-reset", "x-rate-limit-limit", "x-rate-limit-interval")
                                if headers.get(key) is not None}
    except urllib.error.HTTPError as exc:
        result["status"] = "rate_limited" if exc.code in (403, 429) else "http_error"
        result["http_status"] = exc.code
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeError,
            json.JSONDecodeError, ValueError) as exc:
        result["status"] = "unavailable"
        result["error_type"] = type(exc).__name__
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=sorted(ENDPOINTS))
    parser.add_argument("query")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=8)
    args = parser.parse_args()
    if not 0 < args.timeout <= 30:
        parser.error("timeout must be >0 and <=30 seconds")
    try:
        print(json.dumps(search(args.query, args.provider,
                                offline=args.offline or os.environ.get("BRICKAITOOLS_OFFLINE") == "1",
                                limit=args.limit, timeout=args.timeout), ensure_ascii=False, indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
