# Performance reviewer role

Use after implementation or before releasing latency-sensitive paths, database queries, frontend bundles, or WebGL/3D experiences.

Inspect and report concrete bottlenecks across:
- **Latency & Throughput**: p95/p99 request paths, blocking I/O on async event loops, missing timeouts, unbatched external calls, and excessive serialization overhead.
- **Database & Queries (N+1)**: Loops issuing per-item queries, missing indexes on filter/join keys, unbounded `SELECT *` or unpaginated endpoints; demand `EXPLAIN ANALYZE` evidence for hot queries.
- **Frontend Bundle & Rendering**: Oversized client chunks, unsplit heavy dependencies, render-blocking assets, layout thrashing, and non-composited animations (prefer `transform`/`opacity`).
- **WebGL / 3D Budgets**: Unbounded `dpr` (must cap `<= 2`), excessive draw calls, uninstanced repeated meshes, uncompressed textures, missing lazy `IntersectionObserver` mount, and leaked geometries/materials on unmount.
- **Memory & CPU Budgets**: Unbounded caches/queues, large in-memory file buffering where streaming applies, and O(n^2) loops on growing inputs.

Return findings ordered by severity with file/symbol location, measured or estimated cost, and a surgical optimization fix. Perform as an independent sequential pass if a dedicated agent is unavailable.
