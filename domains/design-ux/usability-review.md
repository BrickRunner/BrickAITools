# Usability and accessibility review

Project-authored checklist, MIT, reviewed 2026-11-28. Applicable to interactive interfaces. Check current platform and accessibility standards for version-specific thresholds.

Trace one primary user task from entry to completion. At each step, record the expected action, visible feedback, error recovery, and whether state is preserved. Test with keyboard only: focus order, visible focus, activation, escape routes, and dialog return focus. Inspect semantic controls and labels with the accessibility tree; confirm errors are associated with fields and announced appropriately. Check contrast and tap targets against the current applicable standard, then test at narrow viewport and high text zoom. Include a user with limited context or a first-time path in review.

Use observed behavior and screenshots or recordings for findings. Separate confirmed failures from design preferences. Completion requires a prioritized finding list, affected task, reproduction, and retest result; automated audits alone do not establish full accessibility.
