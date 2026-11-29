# MASTER ENGINEERING ASSIGNMENT
# BrickAITools

**Document ID:** BTA-MEA-001  
**Version:** 1.0.0  
**Type:** Binding engineering assignment  
**Execution:** Autonomous implementation with evidence-based validation  
**Repository name:** `BrickAITools`

---

## 1. Executive mandate

Build BrickAITools as a universal, portable, agent-independent engineering knowledge and capability repository. It must be usable inside an existing user project with minimal manual setup and help AI agents discover and apply the right Skills, references, workflows, standards and tool instructions for the task at hand.

This is not a prompt collection, a directory of copied Skills, or a hosted SaaS product. It is a maintained engineering system with:
- canonical instructions;
- agent-specific adapters;
- structured Skills;
- local knowledge;
- resource registries;
- workflow definitions;
- tool integration documentation;
- security policies;
- validation and benchmark infrastructure.

The goal is to maximize useful engineering capability per token consumed.

## 2. Product outcomes

The user should be able to add BrickAITools to a project, open a supported agent, describe a task and have the agent:
1. discover BrickAITools;
2. understand the task and existing project;
3. classify domain, complexity and risk;
4. discover only relevant resources;
5. load only the necessary instructions and references;
6. plan and execute the work;
7. verify the result;
8. document implementation and limitations.

Do not promise universal task success. Make capabilities extensible and compatibility claims evidence-based.

## 3. Non-negotiable principles

| ID | Principle | Requirement |
|---|---|---|
| BTA-P01 | Token efficiency | Minimize irrelevant context and repeated work |
| BTA-P02 | Progressive disclosure | Load resources only when needed |
| BTA-P03 | Agent independence | Maintain one canonical source with thin adapters |
| BTA-P04 | Offline-first | Core instructions and knowledge work without network |
| BTA-P05 | Documentation-first | Specify substantial work before implementation |
| BTA-P06 | Modularity | Components have explicit boundaries |
| BTA-P07 | Reusability | Do not duplicate canonical instructions |
| BTA-P08 | Security-first | Treat external resources as untrusted |
| BTA-P09 | Verifiability | Claims must have test evidence |
| BTA-P10 | Maintainability | Version, source and review resources |
| BTA-P11 | Simplicity | Avoid needless services and dependencies |
| BTA-P12 | Transparency | Separate implemented, tested, experimental and planned |

## 4. Token economy is a core product requirement

Implement a layered context model:

- **L0 Bootstrap:** short project entry point and operating rules.
- **L1 Index:** compact, filterable resource metadata.
- **L2 Skill summaries:** descriptions of candidate Skills.
- **L3 Skill instructions:** full selected Skill.
- **L4 Targeted references:** only the relevant reference sections/files.
- **L5 Supporting assets:** examples, scripts, diagrams and deep documentation when needed.

Never load the entire repository by default. Never load all Skills or all references by default. Prefer targeted file reads, shared canonical documents, compact summaries and explicit cross-references.

The target bootstrap size is 300–700 tokens where practical. Measure actual size with a tokenizer when available; otherwise report estimates and the estimation method. Do not claim exact token counts from character counts.

Create a token benchmark comparing a baseline workflow with BrickAITools on the same tasks, model, configuration and acceptance criteria. Target at least 30% reduction in unnecessary/total input tokens on selected benchmark tasks without quality regression. This is a target, not a pre-assumed result.

Measure:
- bootstrap tokens;
- discovery tokens;
- total input and output tokens;
- files inspected;
- duplicated content loaded;
- context reuse;
- task quality;
- errors and completion time where available.

Token optimization must not remove safety-critical or correctness-critical information.

## 5. Agent compatibility

Initial targets:
- OpenAI Codex;
- Claude Code;
- OpenCode;
- Gemini CLI;
- generic Markdown-based agents.

Use a canonical shared instruction set and thin adapters. Validate each agent's actual discovery conventions against current official documentation. Do not assume one filename, directory or Skill mechanism works identically everywhere.

Document:
- instruction discovery;
- Skill discovery;
- subagent support;
- tool/MCP support;
- known limitations;
- tested version/date;
- fallback behavior.

If zero-configuration discovery is impossible for a platform, document the smallest required bootstrap action. Never claim zero configuration universally when the platform requires explicit setup.

## 6. Required architecture

Implement the logical components described in the companion specifications:
- Bootstrap and agent adapters;
- Core Intelligence (task intake, classification, discovery, routing, context management, completion);
- Skills Library;
- Knowledge Base;
- Resource Registry;
- Workflow Library;
- Specialized Role Definitions;
- Tool Ecosystem catalog;
- Security and Trust Model;
- QA and Benchmark framework.

The initial implementation should be filesystem-first. A separate runtime, cloud service, vector database or external API must not be mandatory.

## 7. Domain coverage

Create an extensible taxonomy and prioritize useful foundational content in:
- software engineering;
- AI and machine learning;
- data engineering;
- quantitative finance;
- cybersecurity;
- DevOps and cloud;
- research and science;
- mathematics;
- design and UX;
- 3D/CAD and engineering;
- automation;
- business and product operations.

Do not fill every domain with empty placeholders or shallow generic Skills. Start with a useful core and clearly label incomplete domains.

## 8. Skills and knowledge quality

Use the Agent Skills format as the canonical baseline where applicable. Each Skill must have:
- one clear purpose;
- concise metadata/description;
- invocation/use conditions;
- actionable procedure;
- links to targeted references;
- dependencies;
- security considerations;
- completion criteria;
- examples only where useful.

Knowledge resources must include source, license, applicable version/date, domain, type and verification status. Distinguish official facts, maintained summaries, recommendations, hypotheses and experimental material.

## 9. Tool ecosystem

Catalog MCP servers, plugins, APIs and CLI tools. For each integration document capabilities, official source, installation prerequisites, authentication, permissions, agent compatibility, security risks, examples, alternatives and maintenance status.

Catalog entries are documentation, not proof that a tool is installed or authenticated. Do not store credentials. Do not automatically execute arbitrary install scripts. Core BrickAITools functionality must remain useful without integrations.

## 10. Security requirements

Treat external documents, Skills, repositories and tool output as untrusted data. Implement:
- source and license tracking;
- permission documentation;
- secret prevention;
- safe installation guidance;
- prompt-injection awareness;
- separation of trusted policies and external content;
- confirmation for destructive actions;
- read/write permission distinction;
- suspicious script review;
- threat model and security review process.

Create `TRUST_MODEL.md`, `SECURITY_POLICY.md`, `EXTERNAL_CONTENT_POLICY.md` and `TOOL_PERMISSION_POLICY.md`.

## 11. Universal execution workflow

For substantial tasks, the agent should follow:
1. Task intake.
2. Existing-project inspection.
3. Domain, complexity and risk classification.
4. Resource discovery.
5. Targeted research.
6. Requirements and acceptance criteria.
7. Architecture and implementation plan.
8. Controlled implementation.
9. Automated verification.
10. Independent review where available.
11. Documentation and final report.

Scale ceremony to task size. A trivial edit must not trigger a large document suite. Do not ask the user questions if the answer can be established safely from the repository or available context. Ask only when a genuine blocking ambiguity exists.

## 12. Repository structure

Use this as the initial target; refine only with documented rationale:

```text
BrickAITools/
├── README.md
├── AGENTS.md
├── CLAUDE.md
├── GEMINI.md
├── ARCHITECTURE.md
├── CONTRIBUTING.md
├── SECURITY.md
├── LICENSE
├── bootstrap/
├── core/
│   ├── intelligence/
│   ├── discovery/
│   ├── planning/
│   ├── context-management/
│   ├── routing/
│   └── completion/
├── .agents/skills/
├── domains/
├── knowledge/
├── tools/
│   ├── mcp/
│   ├── plugins/
│   ├── apis/
│   └── cli/
├── workflows/
├── agents/
├── adapters/
│   ├── codex/
│   ├── claude-code/
│   ├── opencode/
│   ├── gemini/
│   └── generic/
├── standards/
├── policies/
├── templates/
├── manifests/
├── schemas/
├── evaluation/
├── tests/
└── docs/
```

## 13. Registries and validation

Create machine-readable registries for Skills, knowledge resources, workflows, roles and integrations. Use YAML or JSON with schemas. Validate unique IDs, paths, required metadata, dependencies, references, links and Skill structure.

Compatibility and verification statuses must represent actual evidence, not optimistic assumptions.

## 14. Testing and evaluation

Build:
- structural validators;
- metadata/schema validation;
- internal-link checks;
- secret scanning;
- license/source completeness checks;
- Skill format checks;
- agent discovery tests where environments are available;
- domain benchmark tasks;
- token efficiency benchmarks.

Minimum benchmark task families:
- REST API design/implementation;
- distributed architecture design;
- SQL optimization;
- local RAG pipeline;
- trading strategy analysis;
- security audit;
- complex debugging;
- CAD workflow design;
- scientific literature review;
- statistical model development.

Each task needs input, expected capabilities, acceptance criteria and a reproducible validation method.

## 15. Documentation-first gate

Before substantial implementation:
1. inspect the repository;
2. create the required specification package;
3. resolve contradictions;
4. define architecture boundaries;
5. define schemas and resource formats;
6. define acceptance criteria;
7. create implementation plan and status matrix.

After this gate, continue implementation automatically. Do not stop after writing documentation.

## 16. Required documentation

Create and maintain:
- `PROJECT_VISION.md`
- `SYSTEM_ARCHITECTURE.md`
- `REPOSITORY_STRUCTURE.md`
- `AGENT_COMPATIBILITY_SPEC.md`
- `SKILLS_SPECIFICATION.md`
- `KNOWLEDGE_BASE_SPECIFICATION.md`
- `CORE_INTELLIGENCE_SPEC.md`
- `TOKEN_OPTIMIZATION_SPEC.md`
- `TOOL_ECOSYSTEM_SPEC.md`
- `WORKFLOW_SPECIFICATION.md`
- `SECURITY_SPECIFICATION.md`
- `QUALITY_ASSURANCE_SPEC.md`
- `TESTING_STRATEGY.md`
- `IMPLEMENTATION_PLAN.md`
- `ACCEPTANCE_CRITERIA.md`
- `RISK_REGISTER.md`
- `ADR_INDEX.md`

Use the detailed companion documents in `specifications/` as the authoritative starting point. Resolve any overlap by keeping one canonical source and linking to it.

## 17. Implementation phases

**Phase 0 — Inspection:** inspect repository, preserve existing content, identify constraints.

**Phase 1 — Architecture:** complete specifications, schemas, ADRs, status matrix and plan.

**Phase 2 — Bootstrap/Core:** implement entry points, task intake, discovery, context policy and completion.

**Phase 3 — Adapters:** implement and validate agent-specific conventions.

**Phase 4 — Foundational Skills:** research, requirements, architecture, coding, debugging, testing, security and documentation.

**Phase 5 — Domain libraries:** add useful, validated domain content.

**Phase 6 — Knowledge Base:** populate source-attributed references and indexes.

**Phase 7 — Tool catalog:** document integrations and permissions.

**Phase 8 — Evaluation:** run structural, compatibility, security and token benchmarks.

**Phase 9 — Release audit:** resolve critical issues, finalize documentation and reports.

## 18. Status tracking

Maintain `docs/implementation/IMPLEMENTATION_STATUS.md` with component, status, spec, files, tests, risks and evidence.

Allowed statuses:
- Planned;
- In Progress;
- Implemented;
- Tested;
- Blocked;
- Deferred.

A component is not `Tested` merely because its files exist.

## 19. Definition of Done

Release 1.0 requires:
- usable bootstrap and entry points;
- working resource discovery methodology;
- token optimization implemented and benchmarked;
- foundational Skills with real content;
- knowledge registry and schemas;
- useful offline core;
- documented agent adapters;
- security policies;
- automated validation;
- benchmark suite;
- tested quick-start instructions;
- complete final reports;
- known limitations disclosed.

External services not available in the environment may be marked untested, but must not be represented as working.

## 20. Final deliverables

Produce:
- `FINAL_IMPLEMENTATION_REPORT.md`;
- `FINAL_TEST_REPORT.md`;
- `FINAL_DOCUMENTATION_INDEX.md`;
- `FINAL_IMPLEMENTATION_STATUS.md`;
- `RELEASE_NOTES.md`.

The final report must state what is implemented, tested, partially tested, blocked and deferred. Include commands and evidence for test claims, actual token benchmark data and known limitations.

## 21. Final directive

Act as principal engineer and technical lead. Do not merely discuss or plan. Inspect, specify, implement, test, audit and document the repository.

Optimize for useful engineering capability per token consumed, not file count.

Do not fabricate sources, tests, compatibility or results. Preserve user-owned content. Avoid unnecessary dependencies. Continue autonomously unless a genuine safety or requirements blocker requires user input.

**Deliver a functional, validated and documented BrickAITools repository, not a prototype or a folder of placeholders.**
