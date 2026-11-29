# ADR 0003: Free resource admission and optional sources

Date: 2026-11-28. Status: accepted for implementation under the user's approved integration plan.

## Context

The 33-entry registry covered local instructions and catalog descriptions but lacked cost, secrets, permissions and integration state. The lexical selector could not distinguish current documentation needs or conflicting evidence. The prior Codex suite used 13.86% more input tokens than no toolkit; there was no basis for a paid or hosted default dependency.

## Decision

Retain JSON and filesystem architecture. Add an optional `ecosystem` object to resource records; normalize old records in `core/ecosystem.py`, admitting project-authored local records but treating external records without cost evidence as unverified. Only free local/public resources with reviewed security and available status pass the gate. The opt-in task router returns IDs and reasons, never resource bodies. External public search is a separate opt-in CLI, with bounded response, local rate guard and offline result. Local HTML/PDF extraction is optional; pypdf/Trafilatura are not required by the core. MCP is a pinned, optional Playwright pilot; its preview cannot auto-install or start a server.

## Consequences

All existing IDs and `discover.py`/`context.py` commands stay available. Four tool records are added; their presence does not imply native agent registration. The router can abstain when fresh evidence, a configured MCP or resolution of conflicting sources is missing. A three-way benchmark rejected its automatic use in the host entry; the old entry was restored. Real source authority and semantic correctness still require review; exact token savings must be measured with the same agent model and tasks.

## Alternatives

External hosted search: rejected as a core dependency because a durable free, cardless and sufficiently useful tier was not verified. SearXNG: deferred because self-hosting and upstream terms add operating costs. Vector DB: deferred for 37 metadata records; use local JSON and measured need before SQLite FTS5 or heavier indexing. Filesystem MCP: not installed because local file tools already cover its function and it adds write/delete permissions. GitHub MCP: not installed because it needs a PAT and adds remote action permissions; the public search API covers the identified read-only gap.
