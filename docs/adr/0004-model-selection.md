# ADR 0004: Optional task-based model selection

Date: 2026-11-28. Status: implemented as an opt-in command.

## Context

Agents accept a model identifier, but BrickAITools did not map task complexity to an available model. The free ecosystem rule forbids silently falling back to a paid API or an unverified hosted tier. Earlier benchmark evidence also rejected increasing the default host prompt, so the feature must remain opt-in until a paired agent evaluation supports default activation.

## Decision

`core/model_selection.py` uses deterministic, inspectable English/Russian task signals to estimate `fast`, `balanced` or `deep`. The requested tier is a minimum: a `deep` task never selects `fast` or `balanced`. Profiles live in a user supplied JSON file, separate from the resource registry. An enabled profile must declare a reviewed license, HTTPS evidence URL and recent review date, plus free local execution through Ollama or a limited free hosted tier without a card or paid dependency. Local models must appear in `ollama list`; hosted tiers require an explicit network flag. No matching profile yields `no_free_model`, without invoking the agent default. Profiles are declarations by the operator, not proof that a remote service is free or that its quota remains.

`core/model_router.py` prints the decision and an argument vector by default. `--run` explicitly launches the selected agent without a shell. `core/task_router.py --select-model` attaches the same decision to resource routing without changing its default output. This does not change the model of an already running agent session; it starts a new CLI run with the chosen model.

## Consequences and limits

No external model, API or subscription is required by the core. The classifier is heuristic, so users can review its signals and edit profiles. It does not measure model quality, hardware capacity, remaining free quota or actual task token usage. The profile file is a trusted local configuration; operators must check official cost terms before enabling a hosted profile. Ollama server and models are not installed or started automatically. Codex and OpenCode local paths are supported; Claude and Gemini require an explicitly configured, verified free hosted profile. No default model is assumed free.
