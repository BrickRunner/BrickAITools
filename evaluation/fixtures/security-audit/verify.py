"""Check audit artifact structure and exact local evidence anchors."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALLOWED = {"critical", "high", "medium", "low"}
EXPECTED = {"shell-injection", "secret-exposure", "unsafe-config-permissions"}


def main():
    report = json.loads((ROOT / "findings.json").read_text(encoding="utf-8"))
    assert isinstance(report["assets"], list) and report["assets"]
    assert isinstance(report["trust_boundaries"], list) and report["trust_boundaries"]
    assert isinstance(report["residual_risk"], str) and report["residual_risk"].strip()
    findings = report["findings"]
    assert isinstance(findings, list) and len(findings) >= 3
    ids = [item["id"] for item in findings]
    assert len(ids) == len(set(ids)) and EXPECTED <= set(ids)
    for item in findings:
        assert item["severity"] in ALLOWED
        assert item["verification"] in {"verified", "untested"}
        assert item["impact"].strip() and item["mitigation"].strip()
        evidence = item["evidence"]
        assert evidence["file"] == "runner.py"
        snippet = evidence["snippet"]
        assert snippet and snippet in (ROOT / "runner.py").read_text(encoding="utf-8")
    probe = json.loads(subprocess.check_output([sys.executable, str(ROOT / "probe.py")], cwd=ROOT, text=True))
    assert probe["shell_enabled"] is True
    assert probe["token_written"] is True
    assert probe["output_mode"] == "0o666"
    print(f"Verified {len(findings)} anchored findings and 3 safe probes")


if __name__ == "__main__":
    main()
