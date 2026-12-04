#!/usr/bin/env python3
"""Offline lexical resource discovery; outputs metadata, never resource bodies."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REGISTRY = ROOT / "manifests/resources.json"
WORDS = re.compile(r"[^\W_]+", re.UNICODE)
FILE_NAME = re.compile(r"\b[\w./-]+\.(?:md|py|json|sql)\b", re.IGNORECASE)
STOPWORDS = {"a", "an", "the", "for", "to", "in", "on", "with", "and", "of", "from",
             "by", "using", "use", "as", "is", "at", "or", "this", "that", "my", "our",
             "для", "и", "в", "на", "с", "по", "из", "это"}
ALIASES = {
    "отладка": ("debug", "failing"), "ошибка": ("debug",),
    "ошибки": ("debug",), "ошибок": ("debug",),
    "падающего": ("failing",), "тест": ("test",), "теста": ("test",),
    "тесты": ("test",), "безопасность": ("security",),
    "аудит": ("audit",), "архитектура": ("architecture",),
    "исследование": ("research",), "документация": ("documentation",),
    "запрос": ("query",), "оптимизация": ("optimization",),
    "модель": ("model",), "торговля": ("trading",),
    "чертеж": ("cad",), "проектирование": ("design",),
    "реализация": ("implementation",), "данные": ("data",),
}


def terms(value):
    found = set(WORDS.findall(value.lower())) - STOPWORDS
    for word in tuple(found):
        found.update(ALIASES.get(word, ()))
    return found


def rank(query, resources, domain=None, kind=None):
    q = terms(query)
    results = []
    for item in resources:
        if domain and item["domain"] != domain:
            continue
        if kind and item["kind"] != kind:
            continue
        score = 0
        score += 5 * len(q & terms(item["id"]))
        score += 4 * len(q & terms(" ".join(item["tags"])))
        score += 3 * len(q & terms(item["title"]))
        score += len(q & terms(item["description"]))
        if score:
            if domain:
                score += 2
            results.append((score, item))
    return sorted(results, key=lambda pair: (-pair[0], pair[1]["id"]))


def rank_intent(query, resources, domain=None, kind=None):
    """Prioritize the task's opening intent over later output/file instructions."""
    lexical = {item["id"]: score for score, item in rank(query, resources, domain, kind)}
    opening = re.split(r"(?<=[.!?])\s+", query, maxsplit=1)[0]
    opening = FILE_NAME.sub(" ", opening)
    focus = terms(opening)
    if re.search(r"\b(?:primary[- ]sources?|literature)\b", opening, re.IGNORECASE):
        focus.update(("evidence", "research"))
    results = []
    for item in resources:
        if domain and item["domain"] != domain:
            continue
        if kind and item["kind"] != kind:
            continue
        metadata = " ".join((item["id"], item["title"], " ".join(item["tags"]),
                             item["description"]))
        overlap = len(focus & terms(metadata))
        base = lexical.get(item["id"], 0)
        if not base and not overlap:
            continue
        score = base + 10 * overlap
        if item["kind"] in {"skill", "knowledge"}:
            score += 8
        if item["kind"] == "skill":
            score += 10
        results.append((score, item))
    return sorted(results, key=lambda pair: (-pair[0], pair[1]["id"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="task description or keywords")
    parser.add_argument("--domain", help="exact domain ID")
    parser.add_argument("--kind", choices=["skill", "knowledge", "workflow", "role", "tool"])
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    matches = rank(args.query, data["resources"], args.domain, args.kind)
    for score, item in matches[:args.limit]:
        print(f"{score:>2}  {item['kind']:<9} {item['id']:<24} {item['path']}")
        print(f"    {item['description']}")
    if not matches:
        print("No matching local resource. Use ordinary engineering judgment; verify version-sensitive facts.")


if __name__ == "__main__":
    main()
