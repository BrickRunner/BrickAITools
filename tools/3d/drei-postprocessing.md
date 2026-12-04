# Drei and Postprocessing: 3D scene helpers and shader passes

Official repositories (MIT license): https://github.com/pmndrs/drei and https://github.com/pmndrs/postprocessing . Reviewed 2026-12-04. `@react-three/drei` supplies camera, lighting, environment, and material helpers, while `postprocessing` adds bloom, vignette, and depth-of-field passes for React Three Fiber.

Select only minimal post-processing passes needed for clarity, pin package versions compatible with the project's `three` and React major versions, and verify frame pacing and GPU memory in headless browser audits.
