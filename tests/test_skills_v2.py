"""Tests for v2 core skills, domain packs, and stack detection."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from brickai.core.discovery.discover import detect_project_stack

ROOT = Path(__file__).resolve().parents[1]

CORE_SKILLS = (
    "requirements",
    "architecture-design",
    "controlled-implementation",
    "systematic-debugging",
    "verification",
    "security-review",
)

DOMAIN_PACKS = (
    "frontend-motion-3d",
    "presentation-studio",
    "video-studio",
    "backend-distributed",
    "devops-cloud-sre",
    "qa-automation",
    "data-ai-engineering",
    "product-docs",
    "content-ingestion",
    "auth-and-payments",
    "database-migrations",
    "mobile-crossplatform",
    "growth-seo-analytics",
    "appsec-hardening",
    "load-and-resilience-testing",
    "ai-llm-agents",
)

ALL_V2_SKILLS = [
    *[("core", name) for name in CORE_SKILLS],
    *[("domain-packs", name) for name in DOMAIN_PACKS],
]

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)


def _estimate_tokens(text: str) -> int:
    words = len(text.split())
    return max(int(words * 1.4), len(text) // 4)


@pytest.mark.parametrize(("group", "name"), ALL_V2_SKILLS)
def test_v2_skill_frontmatter_headings_and_token_budget(group: str, name: str) -> None:
    skill_path = ROOT / "skills" / group / name / "SKILL.md"
    assert skill_path.is_file(), f"Missing SKILL.md at {skill_path}"

    text = skill_path.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(text)
    assert match is not None, f"{skill_path} is missing valid YAML frontmatter delimiters"

    frontmatter = yaml.safe_load(match.group(1))
    assert isinstance(frontmatter, dict), f"{skill_path} frontmatter must decode to a mapping"
    assert isinstance(frontmatter.get("name"), str) and frontmatter["name"].strip()
    assert frontmatter["name"] == name
    assert isinstance(frontmatter.get("description"), str) and frontmatter["description"].strip()

    body = match.group(2)
    for heading in ("## When to use", "## Procedure", "## Completion"):
        assert heading in body, f"{skill_path} missing required heading: {heading}"

    tokens = _estimate_tokens(text)
    assert tokens <= 900, f"{skill_path} exceeds 900-token budget ({tokens} tokens)"


def test_detect_project_stack_python_fastapi_pytest(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["fastapi", "pytest"]\n',
        encoding="utf-8",
    )
    (tmp_path / "tests").mkdir()

    stack = detect_project_stack(tmp_path)
    assert "python" in stack["languages"]
    assert "fastapi" in stack["frameworks"]
    assert "pytest" in stack["frameworks"]
    assert "backend-distributed" in stack["recommended_packs"]
    assert "qa-automation" in stack["recommended_packs"]


def test_detect_project_stack_react_threejs(tmp_path: Path) -> None:
    pkg = {
        "name": "studio-demo",
        "dependencies": {"react": "^18.3.0", "three": "^0.168.0"},
    }
    (tmp_path / "package.json").write_text(json.dumps(pkg), encoding="utf-8")

    stack = detect_project_stack(tmp_path)
    assert "javascript/typescript" in stack["languages"]
    assert "react" in stack["frameworks"]
    assert "three" in stack["frameworks"]
    assert "frontend-motion-3d" in stack["recommended_packs"]


def test_detect_project_stack_deck_and_docs(tmp_path: Path) -> None:
    (tmp_path / "deck.manifest.json").write_text('{"title": "Q4 Review"}', encoding="utf-8")
    (tmp_path / "docs").mkdir()

    stack = detect_project_stack(tmp_path)
    assert "presentation-studio" in stack["recommended_packs"]
    assert "product-docs" in stack["recommended_packs"]


def test_detect_project_stack_dockerfile(tmp_path: Path) -> None:
    (tmp_path / "Dockerfile").write_text("FROM python:3.11-slim\n", encoding="utf-8")

    stack = detect_project_stack(tmp_path)
    assert "containers/ci" in stack["infra"]
    assert "devops-cloud-sre" in stack["recommended_packs"]


def test_detect_project_stack_content_ingestion_deps(tmp_path: Path) -> None:
    for pkg in ("docling", "markitdown", "crawl4ai"):
        proj = tmp_path / pkg
        proj.mkdir()
        (proj / "requirements.txt").write_text(f"{pkg}>=0.1.0\n", encoding="utf-8")

        stack = detect_project_stack(proj)
        assert pkg in stack["frameworks"]
        assert "content-ingestion" in stack["recommended_packs"]


def test_detect_project_stack_content_ingestion_docs(tmp_path: Path) -> None:
    pdf_ws = tmp_path / "pdf_ws"
    (pdf_ws / "docs").mkdir(parents=True)
    (pdf_ws / "docs" / "brief.pdf").write_bytes(b"%PDF-1.4\n")
    assert "content-ingestion" in detect_project_stack(pdf_ws)["recommended_packs"]

    docx_ws = tmp_path / "docx_ws"
    (docx_ws / "docs" / "nested").mkdir(parents=True)
    (docx_ws / "docs" / "nested" / "spec.docx").write_bytes(b"PK\x03\x04")
    assert "content-ingestion" in detect_project_stack(docx_ws)["recommended_packs"]


def test_detect_project_stack_new_domain_packs(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["stripe", "alembic", "openai", "bandit", "locust"]\n',
        encoding="utf-8",
    )
    pkg = {
        "name": "mobile-seo-app",
        "dependencies": {"expo": "^51.0.0", "satori": "^0.10.0"},
    }
    (tmp_path / "package.json").write_text(json.dumps(pkg), encoding="utf-8")

    stack = detect_project_stack(tmp_path)
    for expected_pack in (
        "auth-and-payments",
        "database-migrations",
        "ai-llm-agents",
        "mobile-crossplatform",
        "growth-seo-analytics",
        "appsec-hardening",
        "load-and-resilience-testing",
    ):
        assert expected_pack in stack["recommended_packs"]


def test_detect_project_stack_file_markers_alembic_and_flutter(tmp_path: Path) -> None:
    (tmp_path / "alembic.ini").write_text("[alembic]\n", encoding="utf-8")
    (tmp_path / "pubspec.yaml").write_text("name: mobile_app\n", encoding="utf-8")

    stack = detect_project_stack(tmp_path)
    assert "database-migrations" in stack["recommended_packs"]
    assert "mobile-crossplatform" in stack["recommended_packs"]
