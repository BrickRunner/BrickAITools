"""Bounded, explainable task-intent signals for offline resource routing.

A signal needs a domain and an action where the domain is broad. This module
only proposes local resource IDs; the registry admission gate remains separate.
"""
import re


def _has(query, pattern):
    return bool(re.search(pattern, query, re.I))


def classify(query):
    q = query.casefold()
    signals = []

    def add(resource_id, cue):
        if not any(item[0] == resource_id for item in signals):
            signals.append((resource_id, cue))

    creative = _has(q, r"\b(?:poem|sonnet|melody|symphony|joke|song|story)\b")
    creative_task = creative and not _has(q, r"\b(?:build|implement|debug|test|generator|algorithm|application|service)\b")
    ambiguous_model = _has(q, r"\bmodel validation\b") and not _has(
        q, r"\b(?:statistical|machine learning|ml|schema|database)\b")
    if creative_task:
        return {"signals": [], "abstain": True, "ambiguity": False,
                "reason": "Creative task without an engineering outcome"}
    if ambiguous_model:
        return {"signals": [], "abstain": True, "ambiguity": True,
                "reason": "Model type is unspecified"}

    if _has(q, r"\b(?:scientific|literature|peer.reviewed|research|papers?|doi|науч\w*|исследован\w*|публикаци\w*)\b"):
        add("evidence-research", "scientific or research evidence")
    elif _has(q, r"\b(?:conflict|contradic\w*|disagree\w*|противореч\w*|расхожд\w*)\b"):
        add("evidence-research", "conflicting sources")

    ui = _has(q, r"\b(?:ui|interface|dashboard|landing page|web page|mobile .{0,25}screen|animated hero|интерфейс\w*)\b")
    if ui and _has(q, r"\b(?:create|design|build|make|implement|созда\w*|разработа\w*)\b"):
        add("interface-design", "UI creation or design")
    if _has(q, r"\b(?:keyboard|accessibility|a11y|доступност\w*|клавиатур\w*)\b"):
        add("usability-review", "accessibility review")

    debugging = _has(q, r"\b(?:debug|failing|failure|flaky|intermittent|bug|defect|отлад\w*|падающ\w*)\b")
    investigation = _has(q, r"\b(?:investigate|diagnose|repair|fix|исследова\w*|исправ\w*)\b")
    fault = _has(q, r"\b(?:test|error|leak|crash|failure|bug|defect)\b")
    if debugging or investigation and fault:
        add("systematic-debugging", "software failure or fault investigation")

    if _has(q, r"\b(?:fastapi|rest api|rest endpoint)\b"):
        add("rest-api-implementation", "FastAPI or REST endpoint")

    sql = _has(q, r"\bsql\b|\bpostgres(?:ql)?\b")
    performance = _has(q, r"\b(?:slow|latency|performance|optim\w*|tune|plan|explain|expensive|measure|index|ускор\w*|оптимизац\w*)\b")
    change_or_measure = _has(q, r"\b(?:optim\w*|tune|reduce|improve|measure|fix|ускор\w*|оптимизац\w*)\b")
    if sql and performance and (change_or_measure or not _has(q, r"\breview\b")):
        add("sql-optimization", "SQL performance or execution plan")
    elif sql and _has(q, r"\b(?:write|select|query|list|review|запрос)\b"):
        add("sql-query-review", "SQL query construction or review")

    if _has(q, r"\b(?:security|authorization|auth|permissions?|privilege|injection|secrets?|безопасност\w*|авторизац\w*|инъекц\w*)\b"):
        add("security-review", "security, authorization, permissions, or injection")

    if _has(q, r"\b(?:update|sync|align|document|обнов\w*)\b") and _has(
            q, r"\b(?:docs|documentation|readme|tested behavior|документац\w*)\b"):
        add("documentation-sync", "documentation update")

    return {"signals": signals, "abstain": False, "ambiguity": False,
            "reason": None}
