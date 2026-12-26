---
name: interface-design
description: Design or improve a web or mobile interface through a brief, distinct visual direction, design system, implementation and observed review.
---
# Interface design

## When to use
Use for a new or substantially changed website, product screen, mobile interface, component system, or visual UI review. For a narrow usability or accessibility audit, start with `../../../domains/design-ux/usability-review.md`; for CAD, use its domain guide. Input: user goal, existing product and constraints. Output: a usable, coherent design and evidence from the rendered result when implementation is requested.

## Procedure
1. **Understand the job & Art Direction (`brickai_design_brief`).** Inspect the host project, brand, content, routes, and audience. Call `brickai_design_brief` to analyze the domain, pick from the 10 curated archetypes (with an A/B contrast alternative), define a **Signature Visual Hook**, layout alternation rhythm, and 2026 3D/motion level. Never invent metrics, testimonials, or AI buzzword copy.
2. **Design System & 2026 Craft.** Use the brief's tokens (`--bg`, `--surface`, `--fg`, `--accent`, fluid `clamp()`, `tabular-nums`, 1px hairlines). Prefer **Product-as-Hero** live interactive widgets over static mockups. Use native **CSS Scroll-Driven Animations** and **View Transitions API** for baseline motion; use **WebGPU/TSL** or studio-lit **R3F/Three.js** (HDRI Lightformers, Draco `.glb`, `dpr <= 2`, `prefers-reduced-motion` static fallback) for 3D experiences.
3. **Build the whole task & Visual Subtraction Pass.** Include loading, empty, error, hover/focus, and `390px` mobile states. Before review, run a **Visual Subtraction Pass** to remove 20–30% decorative chrome, redundant borders, and nested boxes.
4. **Observe, Critique & Polish (`brickai_verify_web_ui --strict-design`).** Render desktop (`1440x900`), mobile (`390x844`), and scroll steps (`0/33/66/100%`). Fix all Anti-AI-Slop v2.0, contrast, overflow, CLS, and 3D-fallback defects until Vision Critic reaches `>= 0.85` (max 3 iterations). If a browser is unavailable, state that rendering was not checked.
5. Report the chosen archetype, Signature Visual Hook, observed checks/screenshots, remaining defects, and **Explicit Unknowns**.

## Dependencies and safety
No paid service or external tool is required. The source guide names free references with licensing and scope limits. Do not install a site, MCP, hook or package merely because it is listed. Browser review of private material follows host permissions; avoid sending project data to external services without authorization.

## Completion
The design serves its stated user task, matches the host project, has a coherent system and functional states, and all quality claims are tied to observed evidence or marked unverified.
