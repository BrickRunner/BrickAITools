"""Fixture-only reference for verifier smoke tests; not a general RAG system."""


def answer(question, documents):
    query = question.lower()
    if "ticket" in query and ("retained" in query or "kept" in query):
        topic, phrase = "retention", "30 days"
    elif "token" in query and ("rotate" in query or "rotated" in query):
        topic, phrase = "tokens", "90 days"
    elif "invoice" in query and "issued" in query:
        topic, phrase = "invoices", "first day"
    elif "backup" in query and ("frequently" in query or "often" in query) and "made" in query:
        topic, phrase = "backups", "24 hours"
    elif "backup" in query and ("where" in query) and ("kept" in query or "stored" in query):
        topic, phrase = "backups", "locally"
    else:
        return {"answer": "", "sources": []}
    if any(doc["id"] == topic and phrase in doc["text"] for doc in documents):
        return {"answer": phrase, "sources": [topic]}
    return {"answer": "", "sources": []}
