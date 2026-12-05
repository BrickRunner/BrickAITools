# Theatre.js: keyframe and 3D scene choreography

Official repository and Apache-2.0 license: https://github.com/theatre-js/theatre . Reviewed 2026-12-05. Theatre.js is an optional motion design library providing keyframe sequences, curve editors, and camera choreography for DOM, Three.js, and WebGL scenes.

BrickAITools does not bundle, install, or execute Theatre.js by default. Pin `@theatre/core` in your project, keep `@theatre/studio` out of production bundles, and gate animated sequences behind `prefers-reduced-motion` checks.
