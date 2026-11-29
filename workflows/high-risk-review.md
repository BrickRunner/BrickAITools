# High-risk review workflow

Trigger: changes to credentials, permissions, external execution, finance, or destructive operations. Inputs: proposed action, diff, trust map. Output: findings and decision.

1. Identify data, authority, and the external or persistent effects.
2. Review applicable local policy and source provenance.
3. Inspect implementation and tests for injection, leakage, unsafe defaults, and rollback.
4. Run focused checks in a safe environment.
5. Record findings by severity and evidence. Seek user authorization for consequential actions when required.

Completion: no unresolved critical risk and all high findings either resolved or documented as release exceptions.
