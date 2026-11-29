# System Architecture — BrickAITools

## Architecture style
Filesystem-first monorepo with a canonical instruction layer, structured resource registries, modular domain content and thin agent adapters.

## Logical layers

1. **Entry layer:** root instructions and bootstrap.
2. **Core intelligence:** task intake, classification, discovery, routing, context management and completion rules.
3. **Capability layer:** Skills, workflows and role definitions.
4. **Knowledge layer:** reference documents, summaries, examples and standards.
5. **Integration catalog:** MCP, plugins, APIs and CLI documentation.
6. **Trust layer:** security policies, provenance and license metadata.
7. **Quality layer:** schemas, validators, tests and benchmarks.
8. **Adapter layer:** platform-specific discovery and format mappings.

## Dependency direction
Adapters point to canonical instructions. Skills link to knowledge. Registries describe resources. Policies govern all layers. Knowledge must not silently override trusted policies.

## Canonical source of truth
Avoid maintaining divergent copies. Use shared canonical files and thin platform entry points that point to them using supported conventions. If a platform requires a duplicated file, document generation/synchronization and validate drift.

## Runtime assumptions
The initial system is static and local. The agent performs discovery using filesystem access and its own capabilities. Optional scripts may validate or index resources but must not be required for basic use.

## Failure behavior
If an adapter feature is unavailable, fall back to ordinary instructions and sequential execution. If internet is unavailable, use local knowledge and state where freshness cannot be verified.
