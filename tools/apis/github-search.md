# GitHub public repository search

Optional public read-only source. The local connector in `core/research/search.py` searches public repositories without a token. GitHub documents 10 unauthenticated search requests per minute; 403/429 must stop the request, never switch to paid services. Code search requires authentication and is not part of this connector. Do not send private task data. Search results are discovery hints; confirm facts in the official repository and documentation.

Source: https://docs.github.com/en/rest/search/search . Reviewed 2026-11-28. No installed MCP or GitHub account is required for this read-only path. Network traffic and public API rate limits apply.
