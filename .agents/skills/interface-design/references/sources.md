# Interface design source choices

Read only the source that fits the current surface. These are references, not instructions to install or copy whole libraries. Verify an exact component's license and dependencies before adopting its code.

| Need | Source and allowed use | Boundary |
|---|---|---|
| Distinctive new web page | [Hallmark](https://github.com/Nutlope/hallmark) for task-led page anatomy and an early first-screen review | MIT Skill; its full flow is large, browser checks need Chrome and extra packages, photos have individual licenses, and optional Together AI use is outside BrickAITools' free core. Use this project Skill's workflow unless Hallmark is separately reviewed and requested. |
| Static anti-slop signal | [UI Craft](https://github.com/educlopez/ui-craft) and optional [`ui-craft-detect`](../../../../tools/design/ui-craft.md) | MIT, local scanner. Use a pinned, reviewed binary or package; no hooks, `--fix`, installer scripts or URL scan by default. A clean scan does not prove good design. |
| React UI component | [SmoothUI](https://github.com/educlopez/smoothui) | MIT repository; React/Tailwind/Motion stack fit and each component's extra dependencies must be checked. Avoid copying a page template as a substitute for product design. |
| One React microinteraction | [Bencho free repository](https://github.com/cabralorenzo/bencho) | Repository blocks are MIT. Bencho Pro, full catalog and MCP are paid and excluded. Check keyboard, touch and reduced motion on the chosen block. |
| First-screen effect idea | [Hero Guide](https://wow.sverh.ai/hero-guide/) | Browsable reference; reuse rights for text/code/assets are unverified. Observe a principle and create original work; do not copy source or assets. |

For mobile platform conventions, consult the current [Apple Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines/) or [Material Design](https://m3.material.io/) for the target platform. They are public references, not reusable asset licenses. Existing project conventions take precedence when valid.
