#!/usr/bin/env python3
"""Plan and check sources for one task without promoting search hits to facts.

Run as ``python3 -m core.research.task_sources '<task>'`` from the toolkit root.
Only reviewed catalog URLs may be fetched automatically. Public search results
are discovery leads until their owner and applicability are independently checked.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from brickai.core.ecosystem import load_registry, route_task
from brickai.core.research.official import CATALOG, select, verify
from brickai.core.research.search import search

STOP = {"a", "an", "and", "api", "current", "docs", "documentation", "find", "for",
        "in", "latest", "of", "official", "on", "the", "to", "version", "with",
        "найди", "найти", "актуальную", "официальную", "документацию", "по", "для", "сайты"}


def search_phrase(task):
    """Keep task-specific nouns; do not invent a technology or version."""
    words = [w for w in re.findall(r"[^\W_]+", task, re.UNICODE)
             if len(w) > 1 and w.casefold() not in STOP]
    return " ".join(words[:12])[:120] or task[:120]


def parse_version_major(version):
    if not isinstance(version, str):
        raise ValueError("installed version must be a version string")
    match = re.fullmatch(r"v?(\d+)(?:\.\d+){0,3}(?:[-+][A-Za-z0-9.-]+)?", version, re.I)
    if not match:
        raise ValueError("installed version must start with a numeric major version")
    return int(match.group(1))


def detect_installed_version(tool):
    """Read a version from a fixed local CLI; never execute source-provided text."""
    if tool != "opencode":
        raise ValueError("unsupported version probe")
    try:
        run = subprocess.run(["opencode", "--version"], capture_output=True,
                             text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("installed opencode version unavailable") from exc
    if run.returncode:
        raise ValueError("installed opencode version unavailable")
    version = run.stdout.strip()
    parse_version_major(version)
    return version


def investigate(task, *, offline=False, quote=None, installed_version=None,
                detect_tool_version=None, version_probe=detect_installed_version,
                catalog=None, page_check=verify,
                public_search=search, registry=None):
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task must be nonempty")
    if quote is not None and (not isinstance(quote, str) or
                              not 1 <= len(quote.strip()) <= 300):
        raise ValueError("quote must contain 1..300 characters")
    if installed_version is not None and detect_tool_version is not None:
        raise ValueError("choose --installed-version or --detect-tool-version, not both")
    if detect_tool_version is not None:
        installed_version = version_probe(detect_tool_version)
    version_major = parse_version_major(installed_version) if installed_version is not None else None
    route = route_task(task, registry if registry is not None else load_registry(), offline=offline)
    explicit_source = (bool(re.search(r"\b(?:find|locate|identify|official|verify|check|найти|найди|официальн\w*|провер\w*)\b", task, re.I)) and
                       bool(re.search(r"\b(?:docs?|documentation|sources?|websites?|sites?|документац\w*|источник\w*|сайт\w*)\b", task, re.I)))
    required = (quote is not None or installed_version is not None or explicit_source or
                route["status"] == "needs_evidence" and (
        route["needs_fresh_sources"] or route["needs_multiple_sources"] or
        bool(route["source_ids"]) or route["conflict_flag"]))
    result = {"task": task, "internet_needed": required, "offline": offline,
              "search_queries": [], "candidates": [], "selected_source": None,
              "status": "local_only" if not required else "needs_sources",
              "claim_status": "unverified", "checked_at": None,
              "checked_live": False, "checked_url": None,
              "note": "Page reachability and a literal quote match do not verify a task claim or installed version."}
    if quote is not None:
        result["quote_status"] = "not_checked"
    if installed_version is not None:
        result["detected_installed_version" if detect_tool_version else
               "reported_installed_version"] = installed_version
        result["installed_version_origin"] = ("local_cli" if detect_tool_version else
                                              "caller_reported")
        result["version_status"] = "unverified"
    if not required:
        return result
    if offline:
        result["status"] = "offline_needs_sources"
        return result
    corroboration = route["needs_multiple_sources"] or route["conflict_flag"]

    records = catalog if catalog is not None else json.loads(CATALOG.read_text(encoding="utf-8"))["sources"]
    record = select(task, records, version_major=version_major)
    if record:
        candidate = {key: record[key] for key in
                     ("id", "url", "owner", "source_type", "reviewed_at", "version_scope")}
        if "version_major" in record:
            candidate["documented_major"] = record["version_major"]
            if installed_version is None:
                result["version_status"] = "installed_version_not_supplied"
        candidate.update(authority="reviewed_catalog", evidence="catalog_entry",
                         relevance="topic_and_intent", claim_status="unverified")
        result["candidates"].append(candidate)
        # The catalog is the authority boundary; search hits are never fetched.
        checked = page_check(record, quote=quote) if quote is not None else page_check(record)
        candidate["page_status"] = checked["status"]
        candidate["checked_at"] = checked.get("checked_at")
        candidate["title"] = checked.get("title")
        if quote is not None:
            candidate["quote_status"] = checked.get("quote_status", "not_checked")
            result["quote_status"] = candidate["quote_status"]
            if candidate["quote_status"] == "found_in_page" and checked.get("quote_context"):
                candidate["quote_context"] = checked["quote_context"]
                result["quote_context"] = checked["quote_context"]
        if checked["status"] == "page_reachable":
            # A reviewed URL may redirect within its host. Cite the page that
            # was actually opened, while retaining the catalog URL as provenance.
            final_url = checked.get("final_url")
            if not isinstance(final_url, str):
                result["status"] = "reviewed_source_unavailable"
                candidate["page_status"] = "missing_final_url"
                return result
            final = urlparse(final_url)
            original = urlparse(candidate["url"])
            if (final.scheme != "https" or final.hostname != original.hostname or
                    final.username or final.password or final.netloc != original.netloc):
                result["status"] = "reviewed_source_unavailable"
                candidate["page_status"] = "invalid_final_url"
                return result
            candidate["final_url"] = final_url
            result["selected_source"] = final_url
            result["status"] = ("needs_independent_sources" if corroboration else
                                "source_checked_claim_unverified")
            result["checked_at"] = checked["checked_at"]
            result["checked_live"] = True
            result["checked_url"] = final_url
            if installed_version is not None:
                if record.get("version_title_marker"):
                    result["version_status"] = ("major_label_matches_reported" if
                                                checked.get("version_title_marker_found") else
                                                "version_title_marker_missing")
                elif record.get("version_major") == version_major:
                    result["version_status"] = "catalog_scope_matches_reported_unverified"
            if quote is not None and result["quote_status"] != "found_in_page":
                result["status"] = ("quote_not_found" if result["quote_status"] == "not_found_in_page"
                                    else "quote_check_unavailable")
            if not corroboration:
                return result
        else:
            result["status"] = "reviewed_source_unavailable"

    phrase = search_phrase(task)
    scientific = route["classification"] == "scientific"
    technical = bool(re.search(r"\b(?:api|cli|docs?|documentation|framework|library|package|repository|sdk|skills?|документац\w*|библиотек\w*|фреймворк\w*)\b", task, re.I))
    if not scientific and not technical:
        result["status"] = "no_suitable_provider" if not result["selected_source"] else result["status"]
        result["search_status"] = "no_suitable_provider"
        result["note"] = "No configured public search provider covers this task; this does not prove no reliable site exists."
        return result
    provider = "crossref" if scientific else "github"
    latin_terms = re.findall(r"[A-Za-z][A-Za-z0-9_.+-]*", task)
    latin_terms = [term for term in latin_terms if term.casefold() not in STOP]
    provider_query = phrase if scientific else (latin_terms[0] if latin_terms else phrase.split()[0])
    result["search_queries"].append({"provider": provider, "query": provider_query})
    found = public_search(provider_query, provider, limit=3)
    result["search_status"] = found["status"]
    if found["status"] == "ok":
        seen_urls = {item["url"] for item in result["candidates"]}
        for hit in found["results"]:
            if not isinstance(hit, dict) or not isinstance(hit.get("url"), str):
                continue
            url = hit.get("url", "")
            parsed = urlparse(url)
            expected_host = "doi.org" if provider == "crossref" else "github.com"
            if (parsed.scheme != "https" or parsed.hostname != expected_host or
                    parsed.username or parsed.password or url in seen_urls):
                continue
            seen_urls.add(url)
            result["candidates"].append({
                "url": url, "title": hit.get("title", ""),
                "homepage_url": hit.get("homepage_url") if provider == "github" else None,
                "homepage_status": "unverified_metadata" if hit.get("homepage_url") else None,
                "source_type": hit["source_type"], "authority": "unverified_owner",
                "evidence": "public_index_metadata",
                "relevance": ("exact_repository_name" if provider == "github" and
                              hit.get("title", "").casefold().split("/")[-1] == provider_query.casefold()
                              else "unverified"),
                "retrieved_at": found["retrieved_at"], "claim_status": "unverified"})
        if provider == "github":
            result["candidates"].sort(key=lambda item: (
                0 if item.get("authority") == "reviewed_catalog" else
                1 if item.get("relevance") == "exact_repository_name" else 2,
                item["url"]))
        if len(result["candidates"]) > (1 if record else 0) and result["status"] not in {
                "reviewed_source_unavailable", "needs_independent_sources",
                "quote_not_found", "quote_check_unavailable"}:
            result["status"] = "candidates_need_owner_review"
    elif result["status"] not in {"reviewed_source_unavailable", "needs_independent_sources",
                                  "quote_not_found", "quote_check_unavailable"}:
        result["status"] = "search_unavailable"
    if not result["candidates"] and found["status"] == "ok":
        result["status"] = "no_reliable_source"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--quote", help="check normalized exact text on a reviewed page; not a truth check")
    parser.add_argument("--installed-version", help="caller-reported package or CLI version for selecting versioned docs")
    parser.add_argument("--detect-tool-version", choices=("opencode",),
                        help="read the installed OpenCode CLI version with a fixed read-only command")
    args = parser.parse_args()
    try:
        print(json.dumps(investigate(args.task, offline=args.offline, quote=args.quote,
                                     installed_version=args.installed_version,
                                     detect_tool_version=args.detect_tool_version),
                         ensure_ascii=False, indent=2))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
