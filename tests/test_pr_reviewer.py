"""Tests for brickai.core.pr_reviewer multi-agent PR diff review."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from brickai.core.pr_reviewer import (
    SPECIALIST_ROLES,
    collect_diff,
    review_diff_content,
    review_pr,
)
from brickai.core.workflow_engine import SEVERITY_ORDER


def _build_new_file_diff(filepath: str, lines: list[str]) -> str:
    header = [
        f"diff --git a/{filepath} b/{filepath}",
        "new file mode 100644",
        "--- /dev/null",
        f"+++ b/{filepath}",
        f"@@ -0,0 +1,{len(lines)} @@",
    ]
    body = [f"+{line}" for line in lines]
    return "\n".join(header + body) + "\n"


def _init_git_repo(repo_dir: Path) -> None:
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True, text=True)
    subprocess.run(
        ["git", "config", "user.email", "reviewer@example.com"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "BrickAI Reviewer"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
        text=True,
    )


def test_specialist_roles_constant_and_clean_diff() -> None:
    assert SPECIALIST_ROLES == (
        "architecture",
        "security",
        "performance",
        "design-critic",
        "video-director",
    )

    clean_diff = _build_new_file_diff(
        "brickai/core/clean_mod.py",
        [
            "from __future__ import annotations",
            "",
            "def add_numbers(a: int, b: int) -> int:",
            "    return a + b",
        ],
    )
    report = review_diff_content(["brickai/core/clean_mod.py"], clean_diff)
    assert report["ok"] is True
    assert report["status"] == "approved"
    assert report["findings"] == []
    assert report["summary"]["total"] == 0
    assert report["changed_files"] == ["brickai/core/clean_mod.py"]
    assert set(report["roles"].keys()) == set(SPECIALIST_ROLES)
    assert all(info["status"] == "pass" for info in report["roles"].values())
    assert "No issues found across all 5 specialist roles." in report["markdown"]


def test_security_specialist_detects_secrets_exec_sqli_and_xss() -> None:
    aws_token = "AKIA" + "IOSFODNN7EXAMPLE"
    sk_token = "sk-" + "projsecret1234567890"
    py_diff = _build_new_file_diff(
        "service/auth.py",
        [
            f'AWS_KEY = "{aws_token}"',
            f'API_KEY = "{sk_token}"',
            'db_password = "supersecretpassword"',
            "def run_user_code(expr, user_id, cmd):",
            "    eval(expr)",
            "    exec(expr)",
            "    subprocess.run(cmd, shell=True)",
            '    q = f"SELECT id, name FROM users WHERE id = {user_id}"',
            "    return q",
        ],
    )
    tsx_diff = _build_new_file_diff(
        "web/widget.tsx",
        [
            "export function mount(el: HTMLElement, html: string) {",
            "  el.innerHTML = html;",
            "  return <div dangerouslySetInnerHTML={{ __html: html }} />;",
            "}",
        ],
    )

    report = review_diff_content(["service/auth.py", "web/widget.tsx"], py_diff + tsx_diff)
    assert report["status"] == "changes_requested"
    sec_rules = {f["rule"] for f in report["roles"]["security"]["findings"]}
    assert "security.hardcoded-secret" in sec_rules
    assert "security.hardcoded-credential" in sec_rules
    assert "security.unsafe-eval-exec" in sec_rules
    assert "security.subprocess-shell-true" in sec_rules
    assert "security.sql-interpolation" in sec_rules
    assert "security.dom-xss-sink" in sec_rules

    # Raw secrets must never appear in messages or rendered markdown
    assert aws_token not in report["markdown"]
    assert sk_token not in report["markdown"]
    assert "supersecretpassword" not in report["markdown"]


def test_architecture_specialist_detects_large_func_wildcard_circular_future_and_placeholders() -> None:
    long_fn_lines = ["def oversized_handler(x: int) -> int:"] + [
        f"    v_{i} = x + {i}" for i in range(85)
    ] + ["    return v_84"]

    alpha_diff = _build_new_file_diff(
        "brickai/core/alpha_mod.py",
        [
            "from math import *",
            "from brickai.core.beta_mod import helper_b",
            "# TODO: clean this up later",
            "def stub() -> None:",
            "    raise NotImplementedError",
            *long_fn_lines,
        ],
    )
    beta_diff = _build_new_file_diff(
        "brickai/core/beta_mod.py",
        [
            "from __future__ import annotations",
            "from brickai.core.alpha_mod import stub",
            "def helper_b() -> int:",
            "    return 1",
        ],
    )

    report = review_diff_content(
        ["brickai/core/alpha_mod.py", "brickai/core/beta_mod.py"],
        alpha_diff + beta_diff,
    )
    arch_findings = report["roles"]["architecture"]["findings"]
    arch_rules = {f["rule"] for f in arch_findings}
    assert "architecture.large-function" in arch_rules
    assert "architecture.wildcard-import" in arch_rules
    assert "architecture.circular-import" in arch_rules
    assert "architecture.missing-future-annotations" in arch_rules
    assert "architecture.todo-placeholder" in arch_rules
    assert "architecture.not-implemented" in arch_rules

    missing_future_files = [
        f["file"] for f in arch_findings if f["rule"] == "architecture.missing-future-annotations"
    ]
    assert missing_future_files == ["brickai/core/alpha_mod.py"]


def test_performance_specialist_detects_nested_loops_sleep_n_plus_one_and_select_star() -> None:
    perf_diff = _build_new_file_diff(
        "brickai/api_worker.py",
        [
            "from __future__ import annotations",
            "import time",
            "",
            "async def handle_batch(paths, cursor, user_ids):",
            "    time.sleep(0.5)",
            "    for p in paths:",
            "        for line in p.read_text().splitlines():",
            "            pass",
            "    for uid in user_ids:",
            '        cursor.execute("SELECT * FROM orders WHERE user_id = ?", (uid,))',
        ],
    )

    report = review_diff_content(["brickai/api_worker.py"], perf_diff)
    perf_rules = {f["rule"] for f in report["roles"]["performance"]["findings"]}
    assert "performance.nested-loop-io" in perf_rules
    assert "performance.blocking-sleep" in perf_rules
    assert "performance.n-plus-one" in perf_rules
    assert "performance.select-star" in perf_rules


def test_design_critic_specialist_detects_ai_slop_and_passes_clean_hairline() -> None:
    slop_css = _build_new_file_diff(
        "web/slop.css",
        [
            ".card {",
            "  font-family: Inter, Roboto, sans-serif;",
            "  background: linear-gradient(135deg, #6366f1, #22d3ee);",
            "  backdrop-filter: blur(16px);",
            "  border-radius: 24px;",
            "}",
            ".hero {",
            "  background: radial-gradient(circle, #8b5cf6, transparent);",
            "}",
        ],
    )
    slop_report = review_diff_content(["web/slop.css"], slop_css)
    design_rules = {f["rule"] for f in slop_report["roles"]["design-critic"]["findings"]}
    assert "design-critic.backdrop-blur" in design_rules
    assert "design-critic.palette-drift" in design_rules
    assert "design-critic.excessive-gradients" in design_rules
    assert "design-critic.generic-font-stack" in design_rules
    assert "design-critic.missing-hairline" in design_rules

    clean_css = _build_new_file_diff(
        "web/clean.css",
        [
            ".panel {",
            '  font-family: "IBM Plex Sans", system-ui, sans-serif;',
            "  background: #0b0d10;",
            "  border: 1px solid var(--hairline);",
            "  border-radius: 6px;",
            "}",
        ],
    )
    clean_report = review_diff_content(["web/clean.css"], clean_css)
    assert clean_report["roles"]["design-critic"]["findings"] == []


def test_video_director_specialist_validates_video_and_deck_manifests() -> None:
    bad_video = _build_new_file_diff(
        "studio/video.manifest.json",
        [
            "{",
            '  "schema_version": "1.0",',
            '  "title": "Launch Teaser",',
            '  "engine": "hyperframes",',
            '  "scenes": [',
            '    {"id": "intro", "archetype": "title-card", "headline": "Hello"}',
            "  ]",
            "}",
        ],
    )
    bad_empty_scenes = _build_new_file_diff(
        "studio/teaser.video.json",
        [
            "{",
            '  "title": "Empty",',
            '  "fps": 30,',
            '  "resolution": "1920x1080"',
            "}",
        ],
    )
    bad_deck = _build_new_file_diff(
        "studio/deck.manifest.json",
        [
            "{",
            '  "schema_version": 1,',
            '  "title": "Deck",',
            '  "engine": "slidev"',
            "}",
        ],
    )

    report = review_diff_content(
        ["studio/video.manifest.json", "studio/teaser.video.json", "studio/deck.manifest.json"],
        bad_video + bad_empty_scenes + bad_deck,
    )
    vid_rules = {f["rule"] for f in report["roles"]["video-director"]["findings"]}
    assert "video-director.missing-fps" in vid_rules
    assert "video-director.missing-resolution" in vid_rules
    assert "video-director.missing-duration" in vid_rules
    assert "video-director.missing-scenes" in vid_rules
    assert "video-director.missing-slides" in vid_rules

    valid_video = _build_new_file_diff(
        "studio/good_video.manifest.json",
        json.dumps(
            {
                "schema_version": "1.0",
                "title": "Clean Launch",
                "engine": "hyperframes",
                "resolution": "1920x1080",
                "fps": 30,
                "theme": {"bg": "#090d16", "fg": "#f8fafc", "accent": "#f59e0b", "font": "Space Grotesk"},
                "scenes": [{"id": "s1", "archetype": "title-card", "headline": "BrickAI", "duration_sec": 4.0}],
            },
            indent=2,
        ).splitlines(),
    )
    valid_report = review_diff_content(["studio/good_video.manifest.json"], valid_video)
    assert valid_report["roles"]["video-director"]["findings"] == []


def test_aggregate_severity_sorting_across_all_roles() -> None:
    combined_diff = (
        _build_new_file_diff(
            "brickai/bad_api.py",
            [
                "def handler(user_id, items):",
                '    key = "AKIA' + 'IOSFODNN7EXAMPLE"',  # CRITICAL
                "    eval(user_id)",  # HIGH
                '    q = "SELECT * FROM users"',  # MEDIUM (select-star) + missing future (MEDIUM)
                "    # TODO: replace query",  # LOW
            ],
        )
        + _build_new_file_diff(
            "ui/bad.css",
            [
                ".box {",
                "  font-family: Roboto, sans-serif;",  # LOW
                "  backdrop-filter: blur(12px);",  # MEDIUM
                "}",
            ],
        )
        + _build_new_file_diff(
            "video/video.manifest.json",
            ['{"title": "Missing fields"}'],  # HIGH
        )
    )

    report = review_diff_content(
        ["brickai/bad_api.py", "ui/bad.css", "video/video.manifest.json"],
        combined_diff,
    )
    severities = [item["severity"] for item in report["findings"]]
    ranks = [SEVERITY_ORDER[sev] for sev in severities]
    assert ranks == sorted(ranks)
    assert severities[0] == "CRITICAL"
    assert "HIGH" in severities
    assert "MEDIUM" in severities
    assert "LOW" in severities
    assert report["summary"]["has_critical"] is True
    assert report["status"] == "changes_requested"


def test_review_pr_on_temporary_git_repo_and_gh_mock(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git_repo(repo)

    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(repo), check=True, capture_output=True, text=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )

    (repo / "brickai").mkdir()
    (repo / "brickai" / "server.py").write_text(
        "\n".join(
            [
                "import time",
                "async def endpoint(cmd):",
                "    time.sleep(1)",
                "    return eval(cmd)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (repo / "card.css").write_text(
        ".card { backdrop-filter: blur(8px); font-family: Inter; }\n",
        encoding="utf-8",
    )
    subprocess.run(
        ["git", "add", "brickai/server.py", "card.css"],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "Add server and card styles"],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )

    diff_res = collect_diff(base="HEAD~1", head="HEAD", root=repo)
    assert diff_res["mode"] == "git"
    assert set(diff_res["changed_files"]) == {"brickai/server.py", "card.css"}

    # Even with post=True, without pr_number gh pr comment must NOT run
    report = review_pr(base="HEAD~1", head="HEAD", post=True, root=repo)
    assert report["ok"] is True
    assert report["posted"] is False
    assert report["status"] == "changes_requested"
    assert set(report["changed_files"]) == {"brickai/server.py", "card.css"}
    rules = {f["rule"] for f in report["findings"]}
    assert "security.unsafe-eval-exec" in rules
    assert "performance.blocking-sleep" in rules
    assert "architecture.missing-future-annotations" in rules
    assert "design-critic.backdrop-blur" in rules

    # Mocked gh pr diff + gh pr comment when pr_number is set
    fake_pr_diff = _build_new_file_diff("app.py", ["def ok():", "    return eval('1')"])
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if cmd[:3] == ["gh", "pr", "diff"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=fake_pr_diff, stderr="")
        if cmd[:3] == ["gh", "pr", "comment"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="commented\n", stderr="")
        raise AssertionError(f"Unexpected subprocess command: {cmd}")

    with patch("brickai.core.pr_reviewer.subprocess.run", side_effect=fake_run):
        no_post = review_pr(pr_number=42, post=False, root=repo)
        assert no_post["posted"] is False
        assert len(calls) == 1
        assert calls[0] == ["gh", "pr", "diff", "42"]

        calls.clear()
        with_post = review_pr(pr_number=42, post=True, root=repo)
        assert with_post["posted"] is True
        assert with_post["pr_number"] == 42
        assert len(calls) == 2
        assert calls[0] == ["gh", "pr", "diff", "42"]
        assert calls[1][:4] == ["gh", "pr", "comment", "42"]
        assert calls[1][4] == "--body"
        assert "BrickAITools Multi-Agent PR Review" in calls[1][5]


def test_collect_diff_validation_errors(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="existing directory"):
        collect_diff(root=tmp_path / "missing")
    with pytest.raises(ValueError, match="pr_number"):
        collect_diff(pr_number=0, root=tmp_path)
    with pytest.raises(ValueError, match="Invalid git base ref"):
        collect_diff(base="--exec=evil", root=tmp_path)
