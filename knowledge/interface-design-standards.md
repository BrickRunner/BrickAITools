# Interface design standards

Project-authored summary, MIT, reviewed 2026-11-29. Applicable to web and product interfaces; check the latest official sources for version-sensitive thresholds.

- [WCAG 2.2](https://www.w3.org/TR/WCAG22/) supplies testable accessibility criteria. Select the level required by the host project; check contrast, keyboard access, visible focus, reflow, target size and motion relevant to the feature. A passing static scanner covers only some criteria.
- [WAI ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/) supplies interaction patterns and keyboard behavior for custom widgets. Prefer native semantic controls when they fit.
- [Design Tokens Format 2025.10](https://www.designtokens.org/tr/2025.10/) is a cross-tool format for shared design decisions. Use it when a project needs exchange across tools or platforms; ordinary CSS variables are enough for a small web-only surface.
- [GOV.UK Design System](https://design-system.service.gov.uk/) provides researched service patterns, particularly forms, errors and task flows. Adapt the interaction principle to the host product; its visual identity is not a generic template. Site content is under Open Government Licence v3.0 except where stated.

These sources help assess usability and consistency. They do not replace user research or testing with the intended audience. Record whether a finding comes from an observed failure, a standard, or a design preference.
