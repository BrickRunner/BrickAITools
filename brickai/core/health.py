#!/usr/bin/env python3
"""Offline registry health: paths, review age and admission status."""
import argparse
import json
import shutil
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

try:
    from brickai.core.ecosystem import admitted, load_registry, metadata
except ModuleNotFoundError:  # direct `python3 core/health.py`
    from ecosystem import admitted, load_registry, metadata

ROOT = Path(__file__).resolve().parents[2]
ALLOWED_HOSTS = {"github.com", "docs.github.com", "www.crossref.org"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def link_status(url, timeout=5):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        return "not_checked"
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "BrickAITools-health/1.0"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=timeout) as response:
            return "reachable" if response.status == 200 else "unknown"
    except urllib.error.HTTPError as exc:
        return "unreachable" if exc.code in (404, 410) else "unknown"
    except (urllib.error.URLError, OSError, TimeoutError):
        return "unknown"


def check(resources, *, root=ROOT, today=None, max_age_days=180, network=False):
    today = today or date.today()
    rows = []
    for item in resources:
        meta = metadata(item)
        rel = Path(item["path"])
        resolved = (Path(root) / rel).resolve()
        path_ok = not rel.is_absolute() and ".." not in rel.parts and resolved.is_relative_to(Path(root).resolve()) and resolved.is_file()
        reviewed = meta["last_verified_at"]
        try:
            age = (today - date.fromisoformat(reviewed)).days if reviewed else None
        except (TypeError, ValueError):
            age = None
        status = "missing" if not path_ok else "stale" if age is None or age > max_age_days else "available"
        row = {"id": item["id"], "status": status,
               "age_days": age, "admitted": admitted(item) and status == "available"}
        if item.get("ecosystem", {}).get("category") == "mcp":
            row["node_available"] = shutil.which("node") is not None
        if network and meta["official_url"]:
            row["url_status"] = link_status(meta["official_url"])
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-age-days", type=int, default=180)
    parser.add_argument("--network", action="store_true", help="HEAD-check allowlisted official URLs")
    args = parser.parse_args()
    if args.max_age_days < 0:
        parser.error("max-age-days must be nonnegative")
    print(json.dumps(check(load_registry(), max_age_days=args.max_age_days,
                           network=args.network), indent=2))


if __name__ == "__main__":
    main()
