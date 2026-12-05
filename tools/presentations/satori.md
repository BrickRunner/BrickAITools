# Satori: HTML and JSX to crisp SVG rendering

Official repository and MPL-2.0 license: https://github.com/vercel/satori . Reviewed 2026-12-05. Satori is an optional library by Vercel that converts React/JSX flexbox layouts and embedded fonts directly into deterministic SVG cards, social previews, and slide visuals.

BrickAITools does not bundle, install, or execute Satori by default. Load local font buffers explicitly, restrict layouts to Satori's supported CSS Flexbox subset, and convert SVG output to PNG locally (e.g., via Resvg) when raster assets are required.
