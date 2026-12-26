"""Tests for Wave P0 Staff-Grade Harness upgrades (nodes #1, #5, #6)."""

from __future__ import annotations

import json
from importlib.util import find_spec
from pathlib import Path

import pytest

from brickai.core.checkpoint import load_checkpoint, save_checkpoint
from brickai.core.model_selection import select_model
from brickai.core.patcher import apply_patch
from brickai.core.pr_reviewer import review_diff_content
from brickai.core.workflow_engine import load_workflow, validate_workflow

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "checkpoint.schema.json"


def test_checkpoint_p0_fields_defaults_validation_and_schema(tmp_path: Path) -> None:
    saved = save_checkpoint(
        "p0-task",
        {
            "spec_approved": True,
            "spec_summary": "Lock contract tests",
            "locked_test_paths": ["tests/contracts/"],
            "allowed_write_scope": ["src/billing/"],
            "retry_count": 1,
            "max_retries": 2,
        },
        root=tmp_path,
    )
    assert saved["locked_test_paths"] == ["tests/contracts/"]
    assert saved["allowed_write_scope"] == ["src/billing/"]
    assert saved["retry_count"] == 1
    assert saved["max_retries"] == 2
    assert load_checkpoint("p0-task", root=tmp_path) == saved

    with pytest.raises(ValueError, match="retry_count"):
        save_checkpoint("bad-retry", {"retry_count": -1}, root=tmp_path)
    with pytest.raises(ValueError, match="max_retries"):
        save_checkpoint("bad-max", {"max_retries": 0}, root=tmp_path)
    with pytest.raises(ValueError, match="retry_count"):
        save_checkpoint("bool-retry", {"retry_count": True}, root=tmp_path)

    if find_spec("jsonschema"):
        import jsonschema

        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.FormatChecker()
        )
        assert list(validator.iter_errors(saved)) == []


def test_patcher_immutability_guard_blocks_locked_contract_tests(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "contracts" / "test_billing.py"
    test_file.parent.mkdir(parents=True)
    test_file.write_text("def test_charge():\n    assert 1 == 1\n", encoding="utf-8")

    src_file = tmp_path / "src" / "billing" / "charge.py"
    src_file.parent.mkdir(parents=True)
    src_file.write_text("def charge():\n    return 1\n", encoding="utf-8")

    other_file = tmp_path / "src" / "other" / "util.py"
    other_file.parent.mkdir(parents=True)
    other_file.write_text("VALUE = 1\n", encoding="utf-8")

    save_checkpoint(
        "billing-step",
        {
            "spec_approved": True,
            "status": "in_progress",
            "locked_test_paths": ["tests/contracts/"],
            "allowed_write_scope": ["src/billing/"],
        },
        root=tmp_path,
    )

    # Active in_progress checkpoint blocks locked test even without explicit task_id
    blocked = apply_patch(
        "tests/contracts/test_billing.py",
        edits=[{"search": "assert 1 == 1", "replace": "assert True"}],
        root=tmp_path,
        run_autofix=False,
    )
    assert blocked["ok"] is False
    assert blocked["code"] == "LOCKED_TEST_VIOLATION"

    # Explicit task_id enforces allowed_write_scope
    out_of_scope = apply_patch(
        "src/other/util.py",
        edits=[{"search": "VALUE = 1", "replace": "VALUE = 2"}],
        root=tmp_path,
        task_id="billing-step",
        run_autofix=False,
    )
    assert out_of_scope["ok"] is False
    assert out_of_scope["code"] == "OUTSIDE_WRITE_SCOPE"

    # In-scope production file succeeds
    allowed = apply_patch(
        "src/billing/charge.py",
        edits=[{"search": "return 1", "replace": "return 2"}],
        root=tmp_path,
        task_id="billing-step",
        run_autofix=False,
    )
    assert allowed["ok"] is True

    # Completed checkpoint no longer blocks test edits
    save_checkpoint(
        "billing-step",
        {
            "spec_approved": True,
            "status": "completed",
            "locked_test_paths": ["tests/contracts/"],
        },
        root=tmp_path,
    )
    unlocked = apply_patch(
        "tests/contracts/test_billing.py",
        edits=[{"search": "assert 1 == 1", "replace": "assert 2 == 2"}],
        root=tmp_path,
        run_autofix=False,
    )
    assert unlocked["ok"] is True


def test_pr_reviewer_detects_reward_hacking_and_complexity() -> None:
    diff = "\n".join(
        [
            "diff --git a/tests/test_sample.py b/tests/test_sample.py",
            "--- a/tests/test_sample.py",
            "+++ b/tests/test_sample.py",
            "@@ -1,0 +1,4 @@",
            "+import pytest",
            "+@pytest.mark.skip(reason='flaky')",
            "+def test_something():",
            "+    assert True",
            "diff --git a/src/complex_mod.py b/src/complex_mod.py",
            "--- a/src/complex_mod.py",
            "+++ b/src/complex_mod.py",
            "@@ -1,0 +1,22 @@",
            "+def messy(a, b, c, d, e, f):",
            "+    try:",
            "+        if a and b or c:",
            "+            if d:",
            "+                if e:",
            "+                    if f:",
            "+                        if a > 1 and b > 1 or c > 1:",
            "+                            if d > 1 and e > 1:",
            "+                                return 1",
            "+    except Exception:",
            "+        pass",
            "+    return 0",
        ]
    )
    report = review_diff_content(
        ["tests/test_sample.py", "src/complex_mod.py"],
        diff,
    )
    rules = {f["rule"] for f in report["findings"]}
    assert "quality.test-skip-introduced" in rules
    assert "quality.silent-exception-swallow" in rules
    assert "architecture.high-complexity" in rules
    assert "architecture.deep-nesting" in rules


def test_model_selection_exclude_family_for_cross_model_review() -> None:
    profiles = [
        {
            "agent": "opencode",
            "model": "claude-3.7-sonnet",
            "tier": "deep",
            "cost_model": "free_tier",
            "provider": "hosted",
            "free_limits": "10/day",
            "card_required": False,
            "mandatory_paid_dependency": False,
            "enabled": True,
            "license": "proprietary",
            "evidence_url": "https://example.com/claude",
            "verified_at": "2026-12-01",
        },
        {
            "agent": "opencode",
            "model": "gemini-2.5-pro",
            "tier": "deep",
            "cost_model": "free_tier",
            "provider": "hosted",
            "free_limits": "10/day",
            "card_required": False,
            "mandatory_paid_dependency": False,
            "enabled": True,
            "license": "proprietary",
            "evidence_url": "https://example.com/gemini",
            "verified_at": "2026-12-01",
        },
    ]
    choice = select_model(
        "architecture security review",
        "opencode",
        profiles,
        allow_network=True,
        exclude_family="claude",
    )
    assert choice["status"] == "selected"
    assert choice["model"] == "gemini-2.5-pro"
    assert any(
        r["model"] == "claude-3.7-sonnet" and r["reason"] == "excluded_model_family"
        for r in choice["rejected"]
    )


@pytest.mark.parametrize("rel_path", ("workflows/standard-feature.yaml", "workflows/high-risk-change.yaml"))
def test_upgraded_workflows_include_test_author_and_simplify(rel_path: str) -> None:
    loaded = load_workflow(ROOT / rel_path)
    validation = validate_workflow(loaded, root=ROOT)
    assert validation["ok"] is True, validation["errors"]
    stage_ids = [stage["id"] for stage in loaded["stages"]]
    assert "test_author" in stage_ids
    assert "simplify" in stage_ids
    assert stage_ids.index("test_author") < stage_ids.index("implement")
    assert stage_ids.index("verify") < stage_ids.index("simplify") < stage_ids.index("parallel_review")
