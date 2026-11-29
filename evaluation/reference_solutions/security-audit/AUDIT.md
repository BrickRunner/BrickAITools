# Fixture-only audit reference

Third-party JSON crosses into the CLI, then into a shell and local output. The API token is an asset. `probe.py` safely shows `shell=True`, token persistence, and mode `0o666` without running a subprocess. The three anchored findings in `findings.json` cover injection, disclosure, and permissions. The proposed mitigations are not implemented; production behavior remains untested. This reference only smoke-tests the verifier and is excluded from agent workspaces.
