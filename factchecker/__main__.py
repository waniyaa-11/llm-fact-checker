"""Command-line interface.

    python -m factchecker "Albert Einstein was born in Ulm in 1879."
    python -m factchecker --query queries/q6_local_contradicted_claims.rq
    python -m factchecker --query queries/q7_local_inferred_birthplaces.rq --reason
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .pipeline import FactChecker


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="python -m factchecker", description="Fact-check a paragraph against Wikidata.")
    parser.add_argument("text", nargs="?", help="paragraph to check (read from stdin when omitted)")
    parser.add_argument("--query", metavar="FILE", help="run a SPARQL file against the local knowledge base instead")
    parser.add_argument("--reason", action="store_true", help="with --query: apply the OWL 2 RL reasoner first")
    parser.add_argument("--offline", action="store_true", help="use only cached Wikidata answers")
    args = parser.parse_args()

    checker = FactChecker(offline=args.offline)
    if args.query:
        rows = checker.kb.query(Path(args.query).read_text(encoding="utf-8"), reason=args.reason)
        for row in rows:
            print(" | ".join("" if v is None else str(v) for v in row))
        return

    text = args.text if args.text is not None else sys.stdin.read()
    results = checker.check(text)
    if not results:
        print("No checkable claims found. See factchecker/extractor.py for the supported sentence patterns.")
    for r in results:
        print(f"[{r.verdict.label}] {r.claim}")
        print(f"    subject: {r.subject or 'not found'}  |  rules: {', '.join(r.verdict.rules)}")
        print(f"    {r.verdict.explanation}")
        for line in r.verdict.evidence:
            print(f"    - {line}")


if __name__ == "__main__":
    main()
