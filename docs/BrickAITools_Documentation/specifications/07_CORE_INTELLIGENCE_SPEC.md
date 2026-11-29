# Core Intelligence Specification

## Components

### Task Intake
Extract objective, constraints, existing-project context, expected output and acceptance criteria. Avoid asking for facts discoverable from the repository.

### Classification
Classify domain, subdomain, complexity, risk, novelty and likely deliverable type. Classification is a routing aid, not a claim of certainty.

### Discovery
Search registries and compact indexes first. Rank candidate resources using domain, tags, description, task stage, dependencies and risk. Inspect full Skills only after shortlist selection.

### Routing
Select workflow and roles appropriate to task size. A single agent must be able to execute roles sequentially when subagents are unavailable.

### Context Management
Apply L0–L5 progressive disclosure, avoid duplicate loads, maintain a concise task state summary and unload irrelevant context where the platform allows.

### Completion
Evaluate explicit acceptance criteria, tests, documentation and known limitations. Never equate file creation with verified completion.

## Determinism
Use transparent selection rules and record why important resources were selected. Do not require a separate LLM API or online classifier.
