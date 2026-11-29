---
name: documentation-sync
description: Update user and maintainer documentation to match observed behavior and tested setup.
---
# Documentation sync

## When to use
Use after behavior, setup, interfaces, or compatibility changes. Input: diff and test evidence. Output: accurate docs.

## Procedure
1. Identify affected entry points, commands, examples, and compatibility statements.
2. Run or inspect each quick-start command. Make examples copyable and label prerequisites.
3. Update canonical documentation and link from adapters; avoid copying long procedures.
4. Check links, dates, version claims, and evidence labels. Remove obsolete instructions.
5. Summarize user-visible changes and remaining limitations.

## Dependencies and safety
Do not publish docs externally without authorization. Do not present a catalog listing as an installed integration.

## Completion
The documented setup works in the tested environment and untested paths are labeled.
