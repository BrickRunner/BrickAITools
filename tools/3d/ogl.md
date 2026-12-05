# OGL: minimal WebGL shader and geometry library

Official repository and MIT license: https://github.com/oframe/ogl . Reviewed 2026-12-05. OGL is an optional lightweight, low-overhead WebGL2 library ideal for custom GLSL fragment/vertex shaders, postprocessing passes, and fast hero backgrounds without Three.js bundle weight.

BrickAITools does not bundle, install, or execute OGL by default. Clamp device pixel ratio, handle `webglcontextlost` and resize cleanup, and render a static CSS fallback when WebGL is unavailable or `prefers-reduced-motion` is active.
