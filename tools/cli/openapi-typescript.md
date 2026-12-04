# openapi-typescript: OpenAPI schema to TypeScript generator

Official repository and MIT license: https://github.com/openapi-ts/openapi-typescript . Reviewed 2026-12-04. `openapi-typescript` generates static TypeScript type definitions directly from local OpenAPI 3.0/3.1 YAML or JSON specifications without runtime overhead.

Run locally against a committed OpenAPI spec file (`npx openapi-typescript schema.yaml -o types.ts` using a pinned version) so frontend and backend API contracts remain type-checked without manual drift. Verify generated types with `tsc --noEmit`.
