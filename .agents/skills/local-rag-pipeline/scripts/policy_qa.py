"""Conservative offline QA baseline for short English policy sentences.

Input: a question and [{"id": string, "text": string}, ...]. Output:
{"answer": supporting sentence, "sources": [passage ID]} or an empty answer.
Only a few explicit time, frequency, duration, and place relations are covered.
This is a baseline, not a general language model or a semantic grounding judge.
"""
import re

TOKEN = re.compile(r"[a-z0-9]+")
UNIT = r"(?:minutes?|hours?|days?|weeks?|months?|years?)"
ALIASES = {
    "backups": "backup", "tickets": "ticket", "tokens": "token",
    "invoices": "invoice", "made": "make", "created": "make",
    "taken": "make", "rotated": "rotate", "retained": "retain",
    "stored": "store", "issued": "issue", "kept": "keep",
}
STOP = set("a an are be do does for how is long must often should the to when where".split())
RELATIONS = {"make", "rotate", "retain", "store", "issue", "keep"}
UNSUPPORTED_QUALIFIERS = {
    "not", "never", "no", "may", "might", "could", "unless", "except",
    "if", "sometimes", "usually", "typically", "possibly", "probably",
}


def normalized_words(text):
    return [ALIASES.get(word, word) for word in TOKEN.findall(text.casefold())]


def intent(question):
    words = normalized_words(question)
    if words[:2] == ["how", "long"] or words[:3] == ["for", "how", "long"]:
        kind = "duration"
    elif words[:2] == ["how", "often"] or words[:2] == ["how", "frequently"]:
        kind = "frequency"
    elif words[:1] == ["when"]:
        kind = "schedule"
    elif words[:1] == ["where"]:
        kind = "place"
    else:
        return None
    actions = set(words) & RELATIONS
    if actions == {"keep"}:
        actions = {"retain" if kind == "duration" else "store" if kind == "place" else "keep"}
    if len(actions) != 1:
        return None
    action = next(iter(actions))
    topic = set(words) - STOP - RELATIONS - {"frequently", "every"}
    if not topic:
        return None
    return kind, action, topic


def evidence(kind, action, sentence):
    text = " ".join(normalized_words(sentence))
    verbs = {
        "retain": r"(?:retain|keep)", "store": r"(?:store|keep)",
        "make": "make", "rotate": "rotate", "issue": "issue",
    }
    verb = verbs.get(action)
    if verb is None:
        return None
    if kind == "duration" and action in {"retain", "store"}:
        pattern = rf"\b{verb}\s+for\s+(\d+\s+{UNIT})\b"
    elif kind in {"frequency", "schedule"}:
        pattern = rf"\b{verb}\s+every\s+(\d+\s+{UNIT})\b"
        if kind == "schedule":
            calendar = re.search(rf"\b{verb}\s+(on\s+the\s+\w+\s+day\b)", text)
            if calendar:
                return calendar.group(1)
    elif kind == "place" and action == "store":
        pattern = rf"\b{verb}\s+(locally\b|(?:in|at|on)\s+\w+(?:\s+\w+){{0,3}})"
    else:
        return None
    match = re.search(pattern, text)
    return match.group(1) if match else None


def answer(question, documents):
    parsed = intent(question)
    if parsed is None:
        return {"answer": "", "sources": []}
    kind, action, topic = parsed
    seen_ids = set()
    matches = []
    uncertain_evidence = False
    for document in documents:
        if not isinstance(document, dict) or not isinstance(document.get("id"), str) or not isinstance(document.get("text"), str):
            raise ValueError("documents require string id and text")
        source = document["id"]
        if not source or source in seen_ids:
            raise ValueError("document IDs must be nonempty and unique")
        seen_ids.add(source)
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", document["text"].strip()):
            words = normalized_words(sentence)
            if topic <= set(words):
                value = evidence(kind, action, sentence)
                if value is not None:
                    if set(words) & UNSUPPORTED_QUALIFIERS:
                        uncertain_evidence = True
                    else:
                        matches.append((value, sentence, source))
    if uncertain_evidence or not matches or len({value for value, _, _ in matches}) != 1:
        return {"answer": "", "sources": []}
    _, sentence, source = matches[0]
    return {"answer": sentence, "sources": [source]}
