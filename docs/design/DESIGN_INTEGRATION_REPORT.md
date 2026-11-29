# Interface design integration report

Date: 2026-11-29. Scope: approved free-first digital interface design resources; no claim of universal design quality.

## What changed

- `.agents/skills/interface-design/SKILL.md` gives Codex, Claude Code, OpenCode and Gemini CLI a shared on-demand process for brief, visual direction, tokens, implementation and rendered review. Its source guide is opened only when a relevant web resource is needed. `knowledge/interface-design-standards.md` points to WCAG 2.2, WAI ARIA APG, Design Tokens Format 2025.10 and GOV.UK Design System.
- `manifests/resources.json` contains seven new records: the Skill, standards summary, optional UI Craft detector, Hallmark, SmoothUI, Bencho free blocks and Hero Guide. Catalog entries are not installed tools. Hero Guide is `requires_verification` for reuse and never admitted automatically.
- `core/context.py` now filters implicit choices through the resource admission gate, matching `core/task_router.py`. An explicit `--id` still supports manual review of a catalog record.
- Existing `usability-review` and CAD guide continue handling their narrower tasks. No paid MCP, API, account, card, external inference or downloaded assets entered the core.

## Evidence and cost

| Resource | Role | Cost and rights | State |
|---|---|---|---|
| [UI Craft](https://github.com/educlopez/ui-craft) | Optional source scanner | MIT; publisher states no paid tier/account; local CPU/disk | `ui-craft-detect@0.13.0` controlled CSS pilot passed; CLI not installed by BrickAITools |
| [Hallmark](https://github.com/Nutlope/hallmark) | New-page art direction reference | MIT Skill; optional Together AI cloud path excluded; photographs have separate licenses | Catalog only, no full Skill import |
| [SmoothUI](https://github.com/educlopez/smoothui) | React component source | MIT; selected component dependencies and local build costs vary | Catalog only |
| [Bencho free repository](https://github.com/cabralorenzo/bencho) | React microinteraction source | MIT free repository; [Pro/MCP are paid](https://bencho.dev/pricing) | Catalog only |
| [Hero Guide](https://wow.sverh.ai/hero-guide/) | First-screen inspiration | Public page; reuse license not confirmed | Link only, not admitted |
| [W3C WCAG](https://www.w3.org/TR/WCAG22/), [ARIA APG](https://www.w3.org/WAI/ARIA/apg/), [DTCG](https://www.designtokens.org/tr/2025.10/), [GOV.UK](https://design-system.service.gov.uk/) | Official standards and task patterns | Public documentation; attribution/reuse terms vary by source | Project-authored summary, no manuals copied |

The UI Craft pilot tarball SHA-256 was `1111662fde5c05835654891a62ba4e8c50f18cb5aef4bb6db35bf0f5ff86f573`. The controlled bad CSS produced two expected findings and exit 1; clean CSS returned 0; missing file returned 2. This establishes only a narrow static-scan contract. No tool was run on a user's project.

## Verification

`python3 tests/validate.py --require-schema` checked 48 resources with 0 issues. `python3 -m unittest discover -s tests -p 'test*.py' -q` passed 87 tests. The Skill validator returned `Skill is valid!`. Routing chose `interface-design` for landing, dashboard, component and mobile tasks, `usability-review` for a focused accessibility audit and `cad-workflow` for CAD. Generated Codex host instructions exposed the new Skill. In a Codex task, the agent actually read it before writing the page.

An isolated [one-task pair](../../evaluation/runs/design_pair_20261129/summary.json) used Codex CLI 0.172.0, `gpt-6.2-sol`, the same prompt and settings, and a self-contained reading-tracker landing page. Both variants completed, generated working HTML/CSS and passed a Playwright add-book flow without page errors. Playwright screenshots at 1440, 390 and 320 px showed no clipped text or imagery. The first direct Chrome `--window-size` mobile screenshots were misleading and were discarded in favor of Playwright viewports. No blinded human preference test was run.

| Measure from `turn.completed` | Baseline | BrickAITools | Difference |
|---|---:|---:|---:|
| Input tokens, including cached | 159,939 | 177,159 | +10.77% |
| Cached input tokens | 145,280 | 153,856 | +5.90% |
| Output tokens | 5,366 | 5,924 | +10.40% |
| Duration | 125.97 s | 137.16 s | +8.88% |
| UI Craft `unit-mixing` warnings | 4 | 9 | +5 |

The UI Craft warnings are static style signals, not confirmed user-facing defects. The pair does **not** establish a quality improvement or token saving. It is one stochastic run per variant; both inherited a global Sites Skill; the visual comparison was not blind. Results and generated pages are archived under `evaluation/runs/design_pair_20261129/`. The new Skill now explicitly calls for actual browser rendering at 390/320 px when available and asks agents to report when that check cannot be done.

## Remaining work

Agent execution by Claude Code, OpenCode and Gemini CLI, independent designer ratings across varied tasks, production accessibility audits and repeated paired token measurements remain unverified. This is a working design process and reviewed catalog, not a guarantee that every agent designs like a professional team. The extra token cost in this first pair is a quality gate for future prompt reduction, not evidence to enable more automatic context loading.
