# Crossref public metadata

Optional public read-only source for DOI, title, authors and publication date. `core/research/search.py` uses the public Crossref REST endpoint without API key or registration. It does not download full papers or assert that a result is peer reviewed. Follow returned rate-limit headers and 429. Verify claims at the publisher or primary paper.

Source: https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication . Reviewed 2026-11-28. Public mode is free; premium Metadata Plus is not used. Network traffic and changing public limits apply.
