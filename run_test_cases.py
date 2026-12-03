"""Run the hand-written test suite (tests/test_cases.csv) against live Wikidata.

    python run_test_cases.py

Writes results/test_results.csv with input, expected output, actual output and
PASS/FAIL for each case: the evidence section 3.5 of the project brief asks for.
The expected label is for the whole input: CONTRADICTED if any claim is
contradicted, SUPPORTED if all are supported, else UNVERIFIABLE; NO CLAIMS when
nothing was extracted. expected_rule, if given, must appear among the rules fired.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from factchecker import FactChecker
from factchecker.rules import CONTRADICTED, SUPPORTED, UNVERIFIABLE


def overall(results) -> str:
    if not results:
        return "NO CLAIMS"
    labels = {r.verdict.label for r in results}
    if CONTRADICTED in labels:
        return CONTRADICTED
    return SUPPORTED if labels == {SUPPORTED} else UNVERIFIABLE


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    root = Path(__file__).resolve().parent
    with (root / "tests" / "test_cases.csv").open(encoding="utf-8") as f:
        cases = list(csv.DictReader(f))
    checker = FactChecker()
    out_rows, passed = [], 0
    for case in cases:
        results = checker.check(case["input"])
        actual = overall(results)
        rules = sorted({rule for r in results for rule in r.verdict.rules})
        ok = actual == case["expected"] and (not case["expected_rule"] or case["expected_rule"] in rules)
        passed += ok
        out_rows.append({
            "id": case["id"], "category": case["category"], "input": case["input"],
            "expected": case["expected"], "actual": actual,
            "expected_rule": case["expected_rule"], "rules_fired": " ".join(rules),
            "result": "PASS" if ok else "FAIL",
            "triples": "; ".join(f"{r.claim} = {r.verdict.label}" for r in results),
        })
        print(f"{case['id']} {'PASS' if ok else 'FAIL'}  expected={case['expected']:<13} "
              f"actual={actual:<13} rules={' '.join(rules):<10} {case['input']}")
    out = root / "results" / "test_results.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        writer.writeheader()
        writer.writerows(out_rows)
    print(f"\n{passed}/{len(cases)} passed. Details in {out.relative_to(root)}")


if __name__ == "__main__":
    main()
