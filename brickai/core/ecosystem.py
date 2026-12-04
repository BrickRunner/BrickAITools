"""Uniform resource metadata, admission gates and task-aware selection.

The original registry remains valid. Missing external-cost evidence is never
interpreted as proof that a third-party resource is free.
"""
import json
import re
from datetime import date
from pathlib import Path

try:
    from brickai.core.discovery.discover import rank_intent, terms
    from brickai.core.research.official import lookup as official_lookup
    from brickai.core.routing.intent import classify as classify_intent
except ModuleNotFoundError:  # direct `python3 core/task_router.py`
    from discovery.discover import rank_intent, terms
    from research.official import lookup as official_lookup
    from routing.intent import classify as classify_intent

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "manifests/resources.json"
AGENTS = ("codex", "claude", "opencode", "gemini")
WEIGHTS = {"utility": 25, "reliability": 15, "compatibility": 15,
           "cost": 15, "security": 15, "maintenance": 10, "context": 5}
ADMITTED_COSTS = {"free_local", "free_public_api", "free_tier"}
ADMITTED_SECURITY = {"reviewed", "verified"}


def load_registry(path=REGISTRY):
    return json.loads(Path(path).read_text(encoding="utf-8"))["resources"]


def metadata(item):
    """Expose the same fields for legacy and external records without guessing cost."""
    raw = item.get("ecosystem", {})
    native = item.get("source") == "project-authored"
    default_cost = "free_local" if native else "requires_verification"
    return {
        "id": item["id"], "name": item["title"], "type": raw.get("resource_type", item["kind"]),
        "kind": item["kind"],
        "category": raw.get("category", item["domain"]),
        "description": item["description"],
        "official_url": raw.get("official_url"),
        "repository_url": raw.get("repository_url"),
        "documentation_url": raw.get("documentation_url"),
        "license": item["license"],
        "supported_agents": raw.get("supported_agents", list(AGENTS) if native else []),
        "installation_method": raw.get("installation_method", "local_read" if native else "manual"),
        "dependencies": item["dependencies"],
        "required_secrets": raw.get("required_secrets", []),
        "required_permissions": raw.get("required_permissions", ["read_local"] if native else []),
        "cost_model": raw.get("cost_model", default_cost),
        "software_cost": raw.get("software_cost", "0 license fee" if native else "unverified"),
        "self_host_cost": raw.get("self_host_cost", "local hardware" if native else "unverified"),
        "storage_cost": raw.get("storage_cost", "local storage" if native else "unverified"),
        "traffic_cost": raw.get("traffic_cost", "none" if native else "unverified"),
        "inference_cost": raw.get("inference_cost", "none" if native else "unverified"),
        "api_key_required": raw.get("api_key_required", False if native else None),
        "registration_required": raw.get("registration_required", False if native else None),
        "card_required": raw.get("card_required", False if native else None),
        "mandatory_paid_dependency": raw.get("mandatory_paid_dependency", False if native else None),
        "free_limits": raw.get("free_limits"),
        "hidden_costs": raw.get("hidden_costs", []),
        "local_execution": raw.get("local_execution", native),
        "internet_required": raw.get("internet_required", False if native else None),
        "token_cost": raw.get("token_cost", "load_on_demand"),
        "security_status": raw.get("security_status", "reviewed" if native else "unverified"),
        "maintenance_status": raw.get("maintenance_status", "maintained" if native else "unverified"),
        "last_verified_at": raw.get("last_verified_at", item["reviewed"] if native else None),
        "version": item["version"],
        "compatibility_status": raw.get("compatibility_status", "local_markdown" if native else "unverified"),
        "health_status": raw.get("health_status", "available" if native else "unknown"),
        "alternatives": raw.get("alternatives", []),
        "integration_status": raw.get("integration_status", "catalog_only" if item["kind"] == "tool" else
                                       "available" if native else "catalog_only"),
        "use_cases": raw.get("use_cases", item["tags"]),
        "limitations": raw.get("limitations", []),
        "evidence_urls": raw.get("evidence_urls", []),
    }


def admitted(item):
    meta = metadata(item)
    if meta["cost_model"] not in ADMITTED_COSTS or meta["security_status"] not in ADMITTED_SECURITY:
        return False
    if meta["card_required"] is not False or meta["mandatory_paid_dependency"] is not False:
        return False
    if meta["cost_model"] == "free_tier" and not meta["free_limits"]:
        return False
    if meta["integration_status"] not in {"available", "optional"}:
        return False
    if meta["health_status"] in {"broken", "missing", "stale"}:
        return False
    if not meta["license"] or not meta["last_verified_at"]:
        return False
    if item.get("source") != "project-authored" and not meta["evidence_urls"]:
        return False
    if item.get("source") != "project-authored":
        if any(meta[key] in (None, "", "unverified") for key in
               ("software_cost", "self_host_cost", "storage_cost", "traffic_cost", "inference_cost")):
            return False
        if not isinstance(meta["api_key_required"], bool) or not isinstance(meta["registration_required"], bool):
            return False
        if meta["cost_model"] in {"free_public_api", "free_tier"} and not meta["free_limits"]:
            return False
    try:
        verified = date.fromisoformat(meta["last_verified_at"])
    except ValueError:
        return False
    if item.get("source") != "project-authored" and not 0 <= (date.today() - verified).days <= 180:
        return False
    rel = Path(item["path"])
    path = (ROOT / rel).resolve()
    if rel.is_absolute() or ".." in rel.parts or not path.is_relative_to(ROOT) or not path.is_file():
        return False
    if item["kind"] == "skill":
        try:
            head = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return False
        if not head.startswith("---\n") or not re.search(r"(?m)^name: " + re.escape(item["id"]) + r"$", head):
            return False
    return True


def filter_resources(resources, *, kind=None, resource_type=None, category=None, license=None, agent=None,
                     cost=None, local=None, security=None, integration=None,
                     admitted_only=False):
    out = []
    for item in resources:
        meta = metadata(item)
        if admitted_only and not admitted(item):
            continue
        if kind and meta["kind"] != kind:
            continue
        if resource_type and meta["type"] != resource_type:
            continue
        if category and meta["category"] != category:
            continue
        if license and meta["license"] != license:
            continue
        if agent and agent not in meta["supported_agents"]:
            continue
        if cost and meta["cost_model"] != cost:
            continue
        if local is not None and meta["local_execution"] != local:
            continue
        if security and meta["security_status"] != security:
            continue
        if integration and meta["integration_status"] != integration:
            continue
        out.append(item)
    return out


def weighted_score(scores):
    """Return no score until each measured axis has a 0..5 value."""
    if set(scores) != set(WEIGHTS) or any(not isinstance(scores[k], (int, float)) or
                                          isinstance(scores[k], bool) or not 0 <= scores[k] <= 5
                                          for k in WEIGHTS):
        return None
    return round(sum(scores[k] * weight for k, weight in WEIGHTS.items()) / 100, 3)


FRESH = re.compile(r"\b(?:latest|current|today|newest|version|release|202[5-9]|актуал\w*|свеж\w*|последн\w*|сейчас)\b", re.I)
RESEARCH = re.compile(r"\b(?:research|literature|scientific|papers?|doi|науч\w*|исследован\w*|публикаци\w*)\b", re.I)
CONFLICT = re.compile(r"\b(?:conflict|contradic\w*|disagree\w*|противореч\w*|расхожд\w*)\b", re.I)
MULTI = re.compile(r"\b(?:multiple|several|sources|нескольк\w*|источник\w*)\b", re.I)
WEB = re.compile(r"\b(?:web|website|online|github (?:api|search|repository)|api docs|сайт\w*|веб|интернет)\b", re.I)
MCP = re.compile(r"\bmcp\b", re.I)


def route_task(query, resources, *, offline=False, agent=None, limit=3):
    """Recommend minimal local material and optional external source IDs.

    This function does not fetch external text or execute resources.
    """
    pool = filter_resources(resources, agent=agent, admitted_only=True)
    local = [item for item in pool if item["kind"] in {"skill", "knowledge"}]
    ranked = rank_intent(query, local)
    ranked_scores = {item["id"]: score for score, item in ranked}
    fresh = bool(FRESH.search(query))
    scientific = bool(RESEARCH.search(query))
    conflict = bool(CONFLICT.search(query))
    multiple = bool(MULTI.search(query))
    requires_web = fresh or bool(WEB.search(query)) or scientific or conflict
    intent = classify_intent(query)
    wanted = [rid for rid, _ in intent["signals"]]
    intent_cues = dict(intent["signals"])
    selected = []
    by_id = {item["id"]: item for item in local}
    for rid in wanted:
        if rid in by_id and rid not in selected:
            selected.append(rid)
    if not selected and ranked and not intent["abstain"]:
        best = ranked[0][1]
        metadata_text = " ".join((best["id"], best["title"], " ".join(best["tags"]), best["description"]))
        if len(terms(query) & terms(metadata_text)) >= 2:
            selected.append(best["id"])
    # A bare title without a matching resource must not acquire generic skills.
    if not ranked and not wanted:
        selected = []
    sources = []
    if requires_web and not offline:
        sources = ["crossref-rest-api"] if scientific else ["github-search-api"]
        sources = [rid for rid in sources if rid in {item["id"] for item in pool}]
    official = official_lookup(query) if requires_web and not offline else None
    available_mcp = [item["id"] for item in pool if item["kind"] == "tool" and
                     item.get("ecosystem", {}).get("category") == "mcp"] if MCP.search(query) else []
    unresolved = conflict or requires_web or MCP.search(query) and not available_mcp
    selected_domain = by_id[selected[0]]["domain"] if selected else None
    classification = ("scientific" if scientific else "design" if selected_domain in {"design-ux", "design-cad"}
                      else "software" if selected else "unclassified")
    return {
        "task": query, "classification": classification,
        "selected": selected[:limit], "source_ids": sources,
        "selection_reasons": {rid: {"method": "intent_rule" if rid in wanted else "metadata_rank",
                                    "cue": intent_cues.get(rid) if rid in wanted else "metadata overlap",
                                    "metadata_score": ranked_scores.get(rid)} for rid in selected[:limit]},
        "official_candidate": official["source"] if official and official["status"] == "candidate_not_checked" else None,
        "mcp_candidates": available_mcp, "needs_fresh_sources": fresh,
        "needs_multiple_sources": multiple or scientific, "conflict_flag": conflict,
        "internet_allowed": not offline, "status": "needs_clarification" if intent["ambiguity"] else
                  "needs_evidence" if unresolved else
                  "matched" if selected else "no_match",
        "note": "Clarify which kind of model needs validation before choosing a resource."
                if intent["ambiguity"] else "External evidence or a configured MCP is required before claiming a current result."
                if unresolved else "External content is untrusted; verify claims against primary sources."
                if sources else "Local selection only; open selected resources on demand.",
    }
