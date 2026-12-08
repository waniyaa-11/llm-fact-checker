"""Evaluate the fact-checker on FEVER (https://fever.ai/dataset/fever.html).

1. Download the labelled development set into data/:
       https://fever.ai/download/fever/shared_task_dev.jsonl
2. Run, for example:
       python evaluate.py data/shared_task_dev.jsonl --limit 200

Only claims about our domain are used (they mention born, died, capital, ...).
FEVER's labels map onto ours:
    SUPPORTS -> SUPPORTED,  REFUTES -> CONTRADICTED,  NOT ENOUGH INFO -> UNVERIFIABLE
A FEVER claim can yield several triples; the claim's prediction is
REFUTES if any triple is CONTRADICTED, SUPPORTS if every triple is SUPPORTED,
and NOT ENOUGH INFO otherwise (including when no triple was extracted).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

from factchecker import FactChecker
from factchecker.rules import CONTRADICTED, SUPPORTED

LABELS = ["SUPPORTS", "REFUTES", "NOT ENOUGH INFO"]
IN_DOMAIN = re.compile(r"\b(born|died|capital|citizen|married|located)\b", re.I)


def predict(results) -> str:
    labels = {r.verdict.label for r in results}
    if CONTRADICTED in labels:
        return "REFUTES"
    if labels and labels == {SUPPORTED}:
        return "SUPPORTS"
    return "NOT ENOUGH INFO"


def load_fever(path: Path, limit: int, seed: int) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            if item.get("label") in LABELS and IN_DOMAIN.search(item["claim"]):
                rows.append(item)
    random.Random(seed).shuffle(rows)
    return rows[:limit]


def report(gold: list[str], pred: list[str]) -> str:
    lines = [f"Claims evaluated: {len(gold)}",
             f"Accuracy: {sum(g == p for g, p in zip(gold, pred)) / max(len(gold), 1):.3f}", "",
             f"{'label':<17}{'precision':>10}{'recall':>8}{'F1':>8}{'support':>9}"]
    for label in LABELS:
        tp = sum(g == p == label for g, p in zip(gold, pred))
        fp = sum(p == label != g for g, p in zip(gold, pred))
        fn = sum(g == label != p for g, p in zip(gold, pred))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        lines.append(f"{label:<17}{precision:>10.3f}{recall:>8.3f}{f1:>8.3f}{gold.count(label):>9}")
    lines += ["", "Confusion matrix (rows = gold, columns = predicted):",
              " " * 17 + "".join(f"{l[:8]:>10}" for l in LABELS)]
    counts = Counter(zip(gold, pred))
    for g in LABELS:
        lines.append(f"{g:<17}" + "".join(f"{counts[(g, p)]:>10}" for p in LABELS))
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("fever_file", type=Path)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("results/fever_predictions.csv"))
    args = parser.parse_args()

    rows = load_fever(args.fever_file, args.limit, args.seed)
    checker = FactChecker()
    gold, pred, n_triples, no_claims = [], [], [], 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "claim", "gold", "predicted", "triples", "rules"])
        for i, item in enumerate(rows, 1):
            results = checker.check(item["claim"], save=False)
            p = predict(results)
            no_claims += not results
            gold.append(item["label"])
            pred.append(p)
            n_triples.append(len(results))
            writer.writerow([item["id"], item["claim"], item["label"], p,
                             "; ".join(f"{r.claim} = {r.verdict.label}" for r in results),
                             "; ".join(",".join(r.verdict.rules) for r in results)])
            print(f"{i}/{len(rows)}  gold={item['label']:<16} pred={p:<16} {item['claim']}")
    checker.kb.save()
    extracted = [(g, p) for g, p, n in zip(gold, pred, n_triples) if n]
    text = "\n".join([
        f"FEVER shared_task_dev.jsonl, in-domain claims, random sample (seed {args.seed})", "",
        "== All sampled claims ==", report(gold, pred), "",
        f"No triple extracted for {no_claims} of {len(rows)} claims (counted as NOT ENOUGH INFO).", "",
        "== Only claims where at least one triple was extracted ==",
        report([g for g, _ in extracted], [p for _, p in extracted]),
    ])
    print("\n" + text)
    report_path = args.out.with_name("fever_report.txt")
    report_path.write_text(text + "\n", encoding="utf-8")
    print(f"\nPer-claim predictions written to {args.out}; summary in {report_path}")


if __name__ == "__main__":
    main()
