---
name: rest-api-implementation
description: Design and implement a REST API endpoint with explicit contracts, authorization, and behavior tests.
---
# REST API implementation

## When to use
Use for a new or changed HTTP resource endpoint. Input: user story, existing API conventions, data model, and authorization rules. Output: documented contract, implementation, and request tests.

## Procedure
1. Inspect existing routes, response envelopes, authentication, database transactions, and versioning. Define the resource and whether the operation is read, create, update, or delete.
2. Specify method and path, request fields, validation, success status, error bodies, pagination/filter rules, and authorization at the object boundary. Make backwards compatibility explicit.
3. For retried writes, define idempotency behavior and storage lifetime. Do not silently promise exactly-once execution. Design transaction boundaries and distinguish validation from conflict and server errors.
4. Implement the route and persistence changes. Keep parsing, authorization, business logic, and serialization testable. Avoid leaking internal errors or personal data in responses and logs.
5. Test successful requests, invalid input, missing/forbidden access, duplicate/retried writes, concurrency-sensitive behavior where relevant, and pagination edges. Run existing API regression checks.

## Dependencies and safety
Read only the affected project files and the [change verification guide](../../../knowledge/change-verification.md). Follow `../../../policies/SECURITY_POLICY.md` for authentication and data exposure. No particular HTTP framework is required.

## Completion
The contract matches observed responses, authorization is enforced, behavior checks pass, and version or migration effects are documented.
