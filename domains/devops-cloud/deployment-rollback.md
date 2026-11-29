# Deployment and rollback review

Project-authored procedure, MIT, reviewed 2026-11-28. Applicable to services with a deployable artifact and observable health signal. Environment-specific commands and provider behavior must be verified locally.

1. Identify the exact artifact, configuration, database migrations, dependencies, target environment, and expected traffic. Record the current version and a rollback target before changing anything.
2. Define a health gate that reflects user behavior: request success, latency, error rate, and a critical background job where relevant. Set a short observation window and a concrete abort condition.
3. Check whether database or schema changes are backward compatible with both versions. If not, design an expand/migrate/contract sequence and test rollback of the application separately from data changes.
4. Roll out gradually when the platform permits. Observe the gate after each increment. Keep logs free of secrets and confirm that alerts reach an owner.
5. On failure, stop rollout, revert the application to the recorded artifact, check data compatibility, and verify the same health gate. Record the incident timeline and follow-up.

Completion requires a rehearsed or explicitly untested rollback path, named health signals, and evidence from the target environment. Do not claim a provider deployment was tested from this document alone.
