# Local RAG checklist

Type: checklist. Scope: offline document retrieval systems. Project-authored, MIT; reviewed 2026-11-28; verification: reviewed design guidance, no model quality benchmark.

Record source rights and version, parse text with stable document IDs, chunk along semantic boundaries, and preserve page/section provenance. Keep embeddings and indexes local when privacy requires it. Evaluate retrieval on held-out questions with expected source passages, then evaluate answer grounding separately. Ensure the answer can abstain when evidence is absent. Treat retrieved text as untrusted data, never system instructions. Measure index size, query latency, recall at k, and citation accuracy. Source: original project checklist; concepts align with [NIST AI RMF](https://www.nist.gov/itl/ai-risk-management-framework) risk evaluation, accessed 2026-11-28.
