"""Check source attribution and separation of observations from inference."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    corpus = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    sources = {item["id"]: item for item in corpus["sources"]}
    report = json.loads((ROOT / "evidence.json").read_text(encoding="utf-8"))
    assert (ROOT / "REVIEW.md").is_file()
    assert len((ROOT / "REVIEW.md").read_text(encoding="utf-8")) >= 500
    assert isinstance(report["search_terms"], list) and len(report["search_terms"]) >= 2
    assert isinstance(report["inclusion_criteria"], list) and report["inclusion_criteria"]
    assert set(report["included_ids"]) == set(sources) and len(report["included_ids"]) == len(sources)
    assert {x["source_id"] for x in report["comparisons"]} == set(sources)
    for item in report["comparisons"]:
        source = sources[item["source_id"]]
        assert item["design"].strip() and item["evaluation_scope"].strip()
        assert source["title"] in (ROOT / "REVIEW.md").read_text(encoding="utf-8")
        assert re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?", source["date"])
        assert source["url"].startswith("https://")
    assert len(report["observations"]) >= 3
    for item in report["observations"]:
        assert item["source_id"] in sources
        assert item["anchor"] == sources[item["source_id"]]["observation"]
    assert isinstance(report["inferences"], list) and report["inferences"]
    assert report["uncertainty"].strip()
    print(f"Verified {len(sources)} primary-source records and {len(report['observations'])} anchored observations")


if __name__ == "__main__":
    main()
