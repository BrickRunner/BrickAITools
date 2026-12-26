"""Deterministic, opt-in model selection for an agent task.

Only explicitly configured, free and currently available models can be picked.
No model, provider or agent is contacted by the selector.
"""
import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit


AGENTS = ("codex", "claude", "opencode", "gemini")
TIERS = ("fast", "balanced", "deep")
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/+-]{0,127}$")
SIMPLE = re.compile(r"\b(?:typo|spelling|rename|format|comment|readme|опечат\w*|переимен\w*|форматир\w*|комментар\w*)\b", re.I)
IMPLEMENT = re.compile(r"\b(?:implement|build|develop|fix|debug|test|refactor|реализ\w*|разработ\w*|исправ\w*|отлад\w*|тестир\w*|рефактор\w*)\b", re.I)
COMPLEX = re.compile(r"\b(?:architecture|migration|distributed|security|threat|performance|benchmark|интеграц\w*|архитектур\w*|миграц\w*|распредел\w*|безопасност\w*|производительност\w*|бенчмарк\w*)\b", re.I)
SCOPE = re.compile(r"\b(?:multiple|several|end.to.end|across|all components|нескольк\w*|все компонент\w*|полностью|до конца)\b", re.I)
RISK = re.compile(r"\b(?:production|payment|financial|medical|legal|delete|destructive|продакшн|боев\w*|платеж\w*|финанс\w*|медицин\w*|юридичес\w*|удал\w*)\b", re.I)


def assess_complexity(task, *, files=None):
    """Conservative signal based estimate; unknown tasks stay balanced."""
    if not isinstance(task, str) or not task.strip():
        raise ValueError("task must be a nonempty string")
    if files is not None and (not isinstance(files, int) or isinstance(files, bool) or files < 0):
        raise ValueError("files must be a nonnegative integer")
    signals = []
    score = 0
    for pattern, weight, name in ((IMPLEMENT, 1, "implementation"),
                                  (COMPLEX, 2, "architecture_or_integration"),
                                  (SCOPE, 1, "broad_scope"),
                                  (RISK, 3, "high_impact")):
        if pattern.search(task):
            score += weight
            signals.append(name)
    if files is not None and files >= 4:
        score += 1
        signals.append("multiple_files")
    if SIMPLE.search(task) and score <= 1 and "high_impact" not in signals:
        tier = "fast"
    elif score >= 3:
        tier = "deep"
    else:
        tier = "balanced"
    return {"tier": tier, "score": score, "signals": signals,
            "note": "Heuristic estimate; review high-impact tasks before execution."}


def load_profiles(path):
    """Strict parsing prevents a malformed profile from silently selecting a model."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("models"), list):
        raise ValueError("model profile file needs version 1 and a models array")
    seen = set()
    for item in data["models"]:
        if not isinstance(item, dict):
            raise ValueError("model profile must be an object")
        if item.get("agent") not in AGENTS or item.get("tier") not in TIERS:
            raise ValueError("invalid agent or tier")
        if not isinstance(item.get("model"), str) or not MODEL_ID.fullmatch(item["model"]):
            raise ValueError("invalid model identifier")
        key = (item["agent"], item["model"])
        if key in seen:
            raise ValueError("duplicate agent/model profile")
        seen.add(key)
        if item.get("cost_model") not in {"free_local", "free_tier"}:
            raise ValueError("only free_local and free_tier cost models are supported")
        if item.get("card_required") is not False or item.get("mandatory_paid_dependency") is not False:
            raise ValueError("card and paid-dependency evidence must be explicitly false")
        if not isinstance(item.get("enabled"), bool):
            raise ValueError("enabled must be boolean")
        if item["enabled"]:
            if not isinstance(item.get("license"), str) or not item["license"].strip():
                raise ValueError("enabled model requires a reviewed license")
            url = urlsplit(item.get("evidence_url", ""))
            if url.scheme != "https" or not url.hostname or url.username or url.password:
                raise ValueError("enabled model requires a public HTTPS evidence URL")
            try:
                verified = date.fromisoformat(item["verified_at"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("enabled model requires a valid verified_at date") from None
            if not 0 <= (date.today() - verified).days <= 180:
                raise ValueError("model verification is stale")
        if item["cost_model"] == "free_local":
            if item.get("provider") != "ollama" or item["agent"] not in {"codex", "opencode"}:
                raise ValueError("local execution is currently supported only through Ollama on Codex or OpenCode")
        else:
            if item.get("provider") != "hosted" or not item.get("free_limits") or not item.get("evidence_url"):
                raise ValueError("free tier requires provider, limits and official evidence")
            if item["enabled"] and not item.get("free_limits"):
                raise ValueError("enabled free tier needs stated limits")
    return data["models"]


def _ollama_models():
    if not shutil.which("ollama"):
        return set()
    try:
        result = subprocess.run(["ollama", "list"], capture_output=True, text=True,
                                timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    if result.returncode:
        return set()
    return {line.split()[0] for line in result.stdout.splitlines()[1:] if line.split()}


def _matches_model_family(item, excluded_family):
    needle = excluded_family.strip().lower()
    if not needle:
        return False
    haystack = f"{item.get('agent', '')} {item.get('model', '')} {item.get('provider', '')}".lower()
    return needle in haystack


def select_model(task, agent, profiles, *, offline=False, allow_network=False,
                 files=None, installed_models=None, exclude_family=None):
    """Return a decision, never a command to execute or a paid fallback."""
    if agent not in AGENTS:
        raise ValueError("unsupported agent")
    complexity = assess_complexity(task, files=files)
    allowed = {"fast": ("fast", "balanced", "deep"),
               "balanced": ("balanced", "deep"), "deep": ("deep",)}[complexity["tier"]]
    installed = None if installed_models is None else set(installed_models)
    rejected = []
    candidates = []
    for item in profiles:
        if item["agent"] != agent or not item["enabled"]:
            continue
        if exclude_family and _matches_model_family(item, exclude_family):
            rejected.append({"model": item["model"], "reason": "excluded_model_family"})
            continue
        if item["tier"] not in allowed:
            rejected.append({"model": item["model"], "reason": "insufficient_tier"})
            continue
        if item["cost_model"] == "free_local":
            if installed is None:
                installed = _ollama_models()
            if item["model"] not in installed:
                rejected.append({"model": item["model"], "reason": "local_model_unavailable"})
                continue
        elif offline or not allow_network:
            rejected.append({"model": item["model"], "reason": "network_not_authorized"})
            continue
        candidates.append(item)
    candidates.sort(key=lambda item: (allowed.index(item["tier"]),
                                      item["cost_model"] != "free_local", item["model"]))
    chosen = candidates[0] if candidates else None
    return {"agent": agent, "complexity": complexity, "status": "selected" if chosen else "no_free_model",
            "model": chosen["model"] if chosen else None,
            "tier": chosen["tier"] if chosen else None,
            "provider": chosen["provider"] if chosen else None,
            "cost_model": chosen["cost_model"] if chosen else None,
            "rejected": rejected,
            "note": "No verified available free model; agent default was not invoked." if not chosen else
                    "Selection is a heuristic; model quality and remaining free quota are not measured."}


def launch_argv(task, selection):
    """Build an argument vector; callers must opt in to running it."""
    if selection["status"] != "selected":
        raise ValueError("no free model selected")
    agent, model = selection["agent"], selection["model"]
    if agent == "codex":
        args = ["codex", "exec", "-m", model]
        if selection["provider"] == "ollama":
            args += ["--oss", "--local-provider", "ollama"]
        return args + [task]
    if agent == "opencode":
        qualified = "ollama/" + model if selection["provider"] == "ollama" else model
        return ["opencode", "run", "-m", qualified, task]
    if agent == "claude":
        return ["claude", "-p", "--model", model, task]
    return ["gemini", "-m", model, "-p", task]


DEFAULT_CASCADING_TIERS = {
    "codex": {"architect": "o3 / gpt-5 (deep)", "editor": "gpt-4.1-mini / fast", "vision": "gpt-4o (vision)"},
    "claude": {"architect": "claude-opus / sonnet (deep)", "editor": "claude-haiku (fast)", "vision": "claude-sonnet (vision)"},
    "gemini": {"architect": "gemini-pro (deep)", "editor": "gemini-flash (fast)", "vision": "gemini-pro-vision"},
    "opencode": {"architect": "local/reasoning (deep)", "editor": "local/fast (fast)", "vision": None},
}


def route_cascading_models(
    task,
    agent="codex",
    profiles=None,
    *,
    files=None,
    requires_vision=False,
    offline=False,
    allow_network=False,
    installed_models=None,
):
    """Recommend an Architect + Editor (+ optional Vision Critic) cascading pair (ADR-0015)."""
    if agent not in AGENTS:
        raise ValueError("unsupported agent")
    complexity = assess_complexity(task, files=files)
    architect_tier = "deep" if complexity["tier"] == "deep" else "balanced"
    editor_tier = "fast"

    architect_choice = None
    editor_choice = None
    if profiles:
        arch_sel = select_model(
            f"architecture planning: {task}" if architect_tier == "deep" else task,
            agent,
            profiles,
            offline=offline,
            allow_network=allow_network,
            files=files,
            installed_models=installed_models,
        )
        edit_sel = select_model(
            f"typo format {task}",
            agent,
            profiles,
            offline=offline,
            allow_network=allow_network,
            files=1,
            installed_models=installed_models,
        )
        architect_choice = arch_sel.get("model")
        editor_choice = edit_sel.get("model")

    defaults = DEFAULT_CASCADING_TIERS[agent]
    return {
        "agent": agent,
        "complexity": complexity,
        "cascading_mode": "architect+editor",
        "architect_model": {
            "role": "architect",
            "tier": architect_tier,
            "model": architect_choice or defaults["architect"],
            "source": "profile" if architect_choice else "tier_default",
            "responsibility": "AST map analysis, Spec-Gate contract, architectural decisions",
        },
        "editor_model": {
            "role": "editor",
            "tier": editor_tier,
            "model": editor_choice or defaults["editor"],
            "source": "profile" if editor_choice else "tier_default",
            "responsibility": "Compact JSON manifest updates and brickai_patch SEARCH/REPLACE edits",
        },
        "vision_critic_model": (
            {
                "role": "vision_critic",
                "tier": "multimodal",
                "model": defaults["vision"],
                "source": "tier_default",
                "responsibility": "Playwright desktop/mobile/slide PNG visual polish audit",
            }
            if requires_vision
            else None
        ),
    }
