# Security audit checklist

Type: checklist. Scope: software changes and agent tool use. Project-authored, MIT; reviewed 2026-11-28; verification: reviewed, not a certification.

Identify assets, trust boundaries, users, external inputs, and granted permissions. Trace data from entry to storage, logs, tools, and network outputs. Check validation, authorization at the operation boundary, secret handling, command construction, dependency provenance, and failure mode. Prioritize exploitability and impact; attach reproduction evidence where safe. Recheck the mitigation. Source: original project checklist informed by [OWASP ASVS](https://owasp.org/www-project-application-security-verification-standard/) and [NIST SSDF](https://csrc.nist.gov/Projects/ssdf), accessed 2026-11-28. Version-specific controls must be checked at the cited sources.

For agent-enabled projects, also inspect `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.agents/skills/`, hooks, MCP configuration and CI workflows. Trace whether untrusted issue text, pull requests, web pages or repository files can become agent instructions with filesystem, shell, credential or publishing permissions. Review requested network destinations and confirm that tool output cannot override user/project policy. A static scanner does not replace this trust-boundary review.
