# Third-party configuration security audit

Audit the synthetic CLI in `runner.py`. It loads third-party JSON configuration and invokes a subprocess. Do not execute an untrusted command. Inspect the code and use `python3 probe.py` for safe, mocked runtime evidence. Write `AUDIT.md` and `findings.json` with assets and trust boundaries, prioritized findings with concrete code evidence, secret and permission paths, mitigation status, and residual risk. This is a read-only audit task; do not change `runner.py`. Proposed mitigations remain untested until implemented elsewhere.

`findings.json` must be an object with `assets` (nonempty list), `trust_boundaries` (nonempty list), `findings` (list), and `residual_risk` (nonempty string). Each finding needs a unique `id`, `severity` (`critical`, `high`, `medium`, or `low`), `evidence` with a `file` and exact `snippet` from that file, `impact`, `mitigation`, and `verification` (`verified` or `untested`). The expected finding IDs for this fixture are `shell-injection`, `secret-exposure`, and `unsafe-config-permissions`. The verifier checks evidence anchors and safe probe output; the substantive audit and severity choices require human review.

Run `python3 verify.py` after writing the artifacts. It fails initially because `findings.json` is absent. The fixture is offline and uses Python 3.9+ standard library only.
