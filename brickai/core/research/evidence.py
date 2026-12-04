#!/usr/bin/env python3
"""Compare user-supplied claim records without treating them as verified facts."""
import argparse
import json
from collections import defaultdict
from datetime import date
from urllib.parse import urlparse


def assess(records, *, require_independent=2, today=None, max_age_days=None):
    today = today or date.today()
    if not records:
        return {"status": "no_sources", "claims": [], "warnings": ["No evidence; abstain."]}
    groups = defaultdict(list)
    warnings = []
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("claim"), str):
            warnings.append("Malformed evidence record ignored.")
            continue
        claim = " ".join(record["claim"].casefold().split())
        if not claim:
            warnings.append("Empty claim ignored.")
            continue
        url = record.get("url")
        parsed = urlparse(url) if isinstance(url, str) else None
        if not parsed or parsed.scheme != "https" or not parsed.hostname:
            warnings.append("Evidence without HTTPS source ignored.")
            continue
        if max_age_days is not None:
            try:
                age = (today - date.fromisoformat(record["verified_at"])).days
            except (KeyError, TypeError, ValueError):
                warnings.append("Source date missing; current claim unverified.")
                continue
            if age > max_age_days or age < 0:
                warnings.append("Stale or future-dated source ignored.")
                continue
        topic = record.get("topic", "general")
        if not isinstance(topic, str) or not topic.strip():
            warnings.append("Invalid topic ignored.")
            continue
        groups[topic].append({"claim": claim,
                              "host": parsed.hostname.lower(), "url": url})
    claims = []
    status = "consistent_unverified"
    for topic, sources in groups.items():
        statements = {x["claim"] for x in sources if x["claim"]}
        hosts = {x["host"] for x in sources}
        state = ("conflict" if len(statements) > 1 else
                 "consistent_unverified" if len(hosts) >= require_independent else
                 "insufficient")
        if state == "conflict":
            status = "conflict"
        elif state == "insufficient" and status != "conflict":
            status = "insufficient"
        claims.append({"topic": topic, "status": state, "distinct_hosts": len(hosts),
                       "independence_verified": False,
                       "sources": [x["url"] for x in sources]})
    if not claims:
        status = "no_sources"
    warnings.append("These are user-supplied records, not fetched passages. Do not assert a settled claim; inspect primary sources or abstain.")
    return {"status": status, "claims": claims, "warnings": warnings,
            "note": "Matching text on distinct hosts does not establish independent authorship or verify the stated claim, date, or version."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", help="JSON file containing an array of {topic,claim,url,verified_at}")
    parser.add_argument("--max-age-days", type=int)
    args = parser.parse_args()
    if args.max_age_days is not None and args.max_age_days < 0:
        parser.error("max-age-days must be nonnegative")
    with open(args.ledger, encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, list):
        parser.error("ledger must be a JSON array")
    print(json.dumps(assess(data, max_age_days=args.max_age_days), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
