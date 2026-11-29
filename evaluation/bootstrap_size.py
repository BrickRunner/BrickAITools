#!/usr/bin/env python3
"""Report L0 bootstrap size; token count is a labeled estimate unless a tokenizer is supplied."""
import argparse
import importlib.metadata
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = {"codex-opencode": "AGENTS.md", "claude-code": "CLAUDE.md", "gemini-cli": "GEMINI.md"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--encoding", help="optional tiktoken encoding name, e.g. cl100k_base")
    parser.add_argument("--include-start", action="store_true",
                        help="also count optional bootstrap/START.md")
    parser.add_argument("--generated-host", action="store_true",
                        help="compare compact and full generated host entries")
    args = parser.parse_args()
    if args.generated_host and args.include_start:
        parser.error("--include-start applies only to root entries")
    encoder = None
    if args.encoding:
        try:
            import tiktoken
            encoder = tiktoken.get_encoding(args.encoding)
        except (ImportError, ValueError) as exc:
            parser.error(f"cannot load tokenizer: {exc}")
    if args.generated_host:
        sys.path.insert(0, str(ROOT))
        from bootstrap.setup_host import render_entry
        rows = []
        for mode, full_index in (("compact", False), ("full-index", True)):
            body = render_entry("BrickAITools", full_index=full_index)
            row = {"mode": mode, "bytes": len(body.encode("utf-8")), "words": len(body.split())}
            if encoder:
                row["proxy_tokens"] = len(encoder.encode(body))
            rows.append(row)
        print(json.dumps({
            "method": "Exact generated host block; tokenizer count is not provider-reported usage",
            "tokenizer": (f"tiktoken {importlib.metadata.version('tiktoken')}:{args.encoding}"
                          if encoder else None), "rows": rows}, indent=2))
        return
    rows = []
    for agent, entry in ENTRIES.items():
        body = (ROOT / entry).read_text()
        if args.include_start:
            body += (ROOT / "bootstrap/START.md").read_text()
        row = {"agent": agent, "entry": entry, "characters": len(body), "words": len(body.split())}
        if encoder:
            row.update({"tokens": len(encoder.encode(body)), "method": f"tiktoken {importlib.metadata.version('tiktoken')}:{args.encoding}; proxy encoding, not model-reported usage"})
        else:
            row.update({"estimated_tokens": round(len(body) / 4), "method": "characters/4 rough estimate; not exact tokens"})
        rows.append(row)
    print(json.dumps({"level": "L0 entry plus optional START.md" if args.include_start else "L0 entry only",
                      "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
