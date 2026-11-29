# Change verification guide

Type: concept-guide. Scope: software engineering, language independent. Maintained by BrickAITools; original text under MIT license. Reviewed 2026-11-28. Verification: reviewed against the repository's own tests.

The evidence for a change should match its risk. For a parser fix, use an input that previously failed and an adjacent valid input. For a schema change, check serialization and consumers. For a permission change, check both allowed and denied operations. A passing check establishes only the exercised behavior, environment, and version. Record skipped checks and why they could not run. Source provenance: project-authored summary; see the [testing specification](../docs/BrickAITools_Documentation/specifications/13_TESTING_STRATEGY.md).
