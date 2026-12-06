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


def detect_project_stack(root):
    """Detect languages, frameworks, infra, and recommended v2 domain packs for a workspace."""
    workspace = Path(root).resolve()
    languages = set()
    frameworks = set()
    infra = set()
    packs = set()

    if (workspace / "pyproject.toml").is_file() or (workspace / "requirements.txt").is_file() or any(workspace.glob("*.py")):
        languages.add("python")
    if (workspace / "package.json").is_file():
        languages.add("javascript/typescript")
        try:
            pkg = json.loads((workspace / "package.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pkg = {}
        deps = {}
        for section in ("dependencies", "devDependencies", "peerDependencies"):
            if isinstance(pkg.get(section), dict):
                deps.update(pkg[section])
        for fw in ("react", "next", "three", "@react-three/fiber", "gsap", "lenis", "framer-motion", "motion"):
            if fw in deps:
                frameworks.add(fw)
        if any(fw in deps for fw in ("react", "next", "three", "@react-three/fiber", "gsap", "lenis", "framer-motion", "motion")):
            packs.add("frontend-motion-3d")
        if any(pres in deps for pres in ("@slidev/cli", "reveal.js", "@marp-team/marp-cli")):
            frameworks.add("presentations")
            packs.add("presentation-studio")
        if "hyperframes" in deps:
            frameworks.add("hyperframes")
            packs.add("video-studio")
        if "motion-canvas" in deps or any(dep.startswith("@motion-canvas/") for dep in deps):
            frameworks.add("motion-canvas")
            packs.add("video-studio")
        if "playwright" in deps or "@playwright/test" in deps:
            frameworks.add("playwright")
            packs.add("qa-automation")
        js_pack_markers = {
            "auth-and-payments": ("stripe", "next-auth", "auth0"),
            "database-migrations": ("prisma", "drizzle-orm"),
            "mobile-crossplatform": ("react-native", "expo", "capacitor"),
            "growth-seo-analytics": ("next-seo", "sitemap", "@vercel/og", "satori"),
            "appsec-hardening": ("helmet", "cors"),
            "load-and-resilience-testing": ("k6",),
            "ai-llm-agents": ("openai", "anthropic", "langchain", "llamaindex", "mcp"),
        }
        for pack, markers in js_pack_markers.items():
            for marker in markers:
                if marker in deps:
                    frameworks.add(marker)
                    packs.add(pack)

    if (workspace / "go.mod").is_file():
        languages.add("go")
        packs.add("backend-distributed")
    if (workspace / "Cargo.toml").is_file():
        languages.add("rust")
        packs.add("backend-distributed")

    for py_marker in ("pyproject.toml", "requirements.txt"):
        p = workspace / py_marker
        if p.is_file():
            txt = p.read_text(encoding="utf-8", errors="ignore").lower()
            for fw in ("fastapi", "django", "flask", "sqlalchemy", "pydantic"):
                if fw in txt:
                    frameworks.add(fw)
                    packs.add("backend-distributed")
            for data_fw in ("pandas", "numpy", "torch", "scikit-learn", "dbt", "duckdb"):
                if data_fw in txt:
                    frameworks.add(data_fw)
                    packs.add("data-ai-engineering")
            for ingest_fw in ("docling", "markitdown", "crawl4ai"):
                if re.search(rf"(?<![a-z0-9_-]){re.escape(ingest_fw)}(?![a-z0-9_-])", txt):
                    frameworks.add(ingest_fw)
                    packs.add("content-ingestion")
            if re.search(r"(?<![a-z0-9_-])manim(?:ce)?(?![a-z0-9_-])", txt):
                frameworks.add("manim")
                packs.add("video-studio")
            if re.search(r"(?<![a-z0-9_-])hyperframes(?![a-z0-9_-])", txt):
                frameworks.add("hyperframes")
                packs.add("video-studio")
            if "pytest" in txt:
                frameworks.add("pytest")
                packs.add("qa-automation")
            py_pack_markers = {
                "auth-and-payments": ("stripe", "pyjwt", "passlib", "oauthlib"),
                "database-migrations": ("alembic",),
                "appsec-hardening": ("python-jose", "cryptography", "bandit"),
                "load-and-resilience-testing": ("locust", "pytest-benchmark"),
                "ai-llm-agents": ("openai", "anthropic", "langchain", "llamaindex", "mem0ai", "mcp"),
            }
            for pack, markers in py_pack_markers.items():
                for marker in markers:
                    if re.search(rf"(?<![a-z0-9_-]){re.escape(marker)}(?![a-z0-9_-])", txt):
                        frameworks.add(marker)
                        packs.add(pack)

    if (workspace / "tests").is_dir():
        packs.add("qa-automation")
    if (workspace / "site.manifest.json").is_file():
        packs.add("frontend-motion-3d")
    if (workspace / "deck.manifest.json").is_file():
        packs.add("presentation-studio")
    if (workspace / "video.manifest.json").is_file():
        packs.add("video-studio")
    if (workspace / "alembic.ini").is_file():
        frameworks.add("alembic")
        packs.add("database-migrations")
    if (workspace / "pubspec.yaml").is_file():
        frameworks.add("flutter")
        packs.add("mobile-crossplatform")
    if (workspace / "Dockerfile").is_file() or (workspace / ".github" / "workflows").is_dir() or any(workspace.glob("*.tf")):
        infra.add("containers/ci")
        packs.add("devops-cloud-sre")
    docs_dir = workspace / "docs"
    if docs_dir.is_dir() or (workspace / "README.md").is_file():
        packs.add("product-docs")
    if docs_dir.is_dir() and any(
        path.is_file() and path.suffix.lower() in {".pdf", ".docx"}
        for path in docs_dir.rglob("*")
    ):
        packs.add("content-ingestion")

    return {
        "root": str(workspace),
        "languages": sorted(languages),
        "frameworks": sorted(frameworks),
        "infra": sorted(infra),
        "recommended_packs": sorted(packs),
    }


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
