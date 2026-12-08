"""Build the project report (report/report.pdf) from the project's real results.

    python report/build_report.py

Every number in the report is read from files the project produces, so the
report cannot drift from the code:
    results/test_results.csv      (python run_test_cases.py)
    results/fever_predictions.csv (python evaluate.py data/shared_task_dev.jsonl --limit 300)
    results/krr_demo.md           (python demo_krr.py)
    report/figures/*.png          (python report/capture_screenshots.py)
    kb/*.ttl and the unit tests   (read / run here)
The HTML is printed to PDF with Microsoft Edge through Playwright.
"""
from __future__ import annotations

import csv
import html
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from factchecker.kb import KnowledgeBase  # noqa: E402
from factchecker.rules import RULES  # noqa: E402
from factchecker.wikidata import WikidataClient  # noqa: E402

REPORT = ROOT / "report"
LABELS = ["SUPPORTS", "REFUTES", "NOT ENOUGH INFO"]

TITLE = "LLM Hallucination Fact-Checker"
SUBTITLE = "Checking LLM-generated claims about people and places against Wikidata with an ontology and explicit rules"
COURSE = "CS-348 Knowledge Representation and Reasoning"
GROUP = "Group 7"
MEMBERS = [("Syed Ali Asghar", "508491"), ("Waniya Khan", "[Registration no.]"), ("Duaa Amna Durrani", "514986")]
INSTRUCTOR = "[Instructor name]"
REPO = "https://github.com/waniyaa-11/llm-fact-checker"


def esc(x) -> str:
    return html.escape(str(x))


# ------------------------------------------------------------------ data
def unit_tests() -> tuple[int, int]:
    out = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT, capture_output=True, text=True).stdout
    passed = int(m[1]) if (m := re.search(r"(\d+) passed", out)) else 0
    failed = int(m[1]) if (m := re.search(r"(\d+) failed", out)) else 0
    return passed, failed


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def metrics(gold: list[str], pred: list[str]) -> dict:
    out = {"n": len(gold), "acc": sum(g == p for g, p in zip(gold, pred)) / max(len(gold), 1), "per": {}}
    for label in LABELS:
        tp = sum(g == p == label for g, p in zip(gold, pred))
        fp = sum(p == label != g for g, p in zip(gold, pred))
        fn = sum(g == label != p for g, p in zip(gold, pred))
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out["per"][label] = (prec, rec, f1, gold.count(label))
    out["macro_f1"] = sum(v[2] for v in out["per"].values()) / len(LABELS)
    out["confusion"] = Counter(zip(gold, pred))
    return out


def fever() -> dict:
    rows = read_csv(ROOT / "results" / "fever_predictions.csv")
    gold = [r["gold"] for r in rows]
    pred = [r["predicted"] for r in rows]
    extracted = [r for r in rows if r["triples"]]
    res = {"rows": rows, "all": metrics(gold, pred),
           "ext": metrics([r["gold"] for r in extracted], [r["predicted"] for r in extracted]),
           "n_ext": len(extracted), "n_none": len(rows) - len(extracted)}
    rule_counts = Counter(rule for r in rows for group in r["rules"].split(";") for rule in group.strip().split(",") if rule)
    res["rules"] = rule_counts
    errors = [r for r in rows if r["gold"] != r["predicted"]]
    res["n_err"] = len(errors)
    res["err_noparse"] = [r for r in errors if not r["triples"]]
    res["err_nei"] = [r for r in errors if r["triples"] and r["gold"] == "NOT ENOUGH INFO"]
    res["err_wrong"] = [r for r in errors if r["triples"] and r["gold"] != "NOT ENOUGH INFO"]
    # majority-class baseline on the same sample
    majority = Counter(gold).most_common(1)[0]
    res["baseline"] = (majority[0], majority[1] / len(gold))
    # size of the dev set and of its in-domain part (same filter as evaluate.py)
    from evaluate import IN_DOMAIN
    data = ROOT / "data" / "shared_task_dev.jsonl"
    claims = [json.loads(line) for line in data.open(encoding="utf-8")] if data.exists() else []
    res["n_dev"] = len(claims)
    res["n_domain"] = sum(1 for c in claims if c.get("label") in LABELS and IN_DOMAIN.search(c["claim"]))
    return res


def krr_demo() -> tuple[int, int, int]:
    text = (ROOT / "results" / "krr_demo.md").read_text(encoding="utf-8")
    section = text.split("## 3.")[1].split("## 4.")[0]
    passed = len(re.findall(r"\| PASS \|", section))
    failed = len(re.findall(r"\| FAIL \|", section))
    queries = len(re.findall(r"^### Q\d+\.", text, flags=re.M))
    return passed, failed, queries


def kb_info() -> tuple[KnowledgeBase, dict]:
    kb = KnowledgeBase(WikidataClient(ROOT / ".cache" / "wikidata.json", offline=True), ROOT / "kb")
    return kb, kb.stats()


def turtle_block(name: str) -> str:
    text = (ROOT / "kb" / "ontology.ttl").read_text(encoding="utf-8")
    m = re.search(rf"^{re.escape(name)} a .*?(?:\n\n|\Z)", text, flags=re.M | re.S)
    return m.group(0).strip() if m else ""


def cli_example() -> str:
    cmd = [sys.executable, "-m", "factchecker", "--offline",
           "Albert Einstein was born in Germany in 1879. He died in 1965."]
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    lines = [ln for ln in out.splitlines() if not ln.strip().startswith("- Wikidata: Albert Einstein (Q937) - occupation")]
    return "$ python -m factchecker \"Albert Einstein was born in Germany in 1879. He died in 1965.\"\n" + "\n".join(lines)


def loc(path: str) -> int:
    return sum(1 for ln in (ROOT / path).read_text(encoding="utf-8").splitlines() if ln.strip())


# ------------------------------------------------------------- figures
ARCHITECTURE_SVG = """
<svg viewBox="0 0 960 470" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI, Arial, sans-serif" font-size="13">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#333"/></marker>
  </defs>
  <style>
    .box{fill:#fff;stroke:#333;stroke-width:1.3}
    .kb{fill:#eef4fb;stroke:#2b5d8f;stroke-width:1.4}
    .ext{fill:#f6f1e7;stroke:#8a6a2f;stroke-width:1.3}
    .ui{fill:#eef7ee;stroke:#3d7a3d;stroke-width:1.3}
    .t{font-weight:600}
    .s{font-size:11.5px;fill:#333}
    .ln{stroke:#333;stroke-width:1.3;fill:none;marker-end:url(#arr)}
    .dl{stroke:#333;stroke-width:1.2;fill:none;stroke-dasharray:5 4;marker-end:url(#arr)}
  </style>
  <!-- row 1: pipeline -->
  <rect class="box" x="10" y="20" width="140" height="70" rx="6"/>
  <text x="80" y="48" text-anchor="middle" class="t">LLM-generated</text>
  <text x="80" y="66" text-anchor="middle" class="t">paragraph</text>
  <rect class="box" x="190" y="20" width="160" height="70" rx="6"/>
  <text x="270" y="45" text-anchor="middle" class="t">1. Claim extraction</text>
  <text x="270" y="63" text-anchor="middle" class="s">sentence patterns, dates,</text>
  <text x="270" y="78" text-anchor="middle" class="s">negation, pronouns</text>
  <rect class="box" x="390" y="20" width="160" height="70" rx="6"/>
  <text x="470" y="45" text-anchor="middle" class="t">2. Entity linking</text>
  <text x="470" y="63" text-anchor="middle" class="s">name -> Wikidata item,</text>
  <text x="470" y="78" text-anchor="middle" class="s">type check (human / place)</text>
  <rect class="box" x="590" y="20" width="160" height="70" rx="6"/>
  <text x="670" y="45" text-anchor="middle" class="t">3. Rule engine</text>
  <text x="670" y="63" text-anchor="middle" class="s">R1-R9, temporal rules,</text>
  <text x="670" y="78" text-anchor="middle" class="s">explanation + evidence</text>
  <rect class="box" x="790" y="20" width="160" height="70" rx="6"/>
  <text x="870" y="45" text-anchor="middle" class="t">Verdict per claim</text>
  <text x="870" y="63" text-anchor="middle" class="s">SUPPORTED / CONTRADICTED</text>
  <text x="870" y="78" text-anchor="middle" class="s">/ UNVERIFIABLE</text>
  <path class="ln" d="M150,55 L188,55"/>
  <text x="169" y="47" text-anchor="middle" class="s"></text>
  <path class="ln" d="M350,55 L388,55"/>
  <path class="ln" d="M550,55 L588,55"/>
  <path class="ln" d="M750,55 L788,55"/>
  <text x="370" y="110" text-anchor="middle" class="s">triples</text>
  <!-- knowledge base -->
  <rect class="kb" x="390" y="160" width="360" height="130" rx="8"/>
  <text x="570" y="184" text-anchor="middle" class="t">Knowledge base (RDF, RDFLib)</text>
  <rect class="box" x="405" y="198" width="105" height="76" rx="5"/>
  <text x="457" y="222" text-anchor="middle" class="t" font-size="12">ontology.ttl</text>
  <text x="457" y="240" text-anchor="middle" class="s">classes, relations,</text>
  <text x="457" y="255" text-anchor="middle" class="s">OWL axioms</text>
  <rect class="box" x="518" y="198" width="105" height="76" rx="5"/>
  <text x="570" y="222" text-anchor="middle" class="t" font-size="12">facts.ttl</text>
  <text x="570" y="240" text-anchor="middle" class="s">Wikidata facts +</text>
  <text x="570" y="255" text-anchor="middle" class="s">derived facts</text>
  <rect class="box" x="631" y="198" width="105" height="76" rx="5"/>
  <text x="683" y="222" text-anchor="middle" class="t" font-size="12">claims.ttl</text>
  <text x="683" y="240" text-anchor="middle" class="s">checked claims,</text>
  <text x="683" y="255" text-anchor="middle" class="s">verdicts, rules</text>
  <path class="ln" d="M670,90 L670,158"/>
  <path class="ln" d="M650,158 L650,92"/>
  <text x="700" y="128" class="s">values, reach,</text>
  <text x="700" y="143" class="s">lifespan</text>
  <text x="600" y="128" text-anchor="end" class="s">axioms drive</text>
  <text x="600" y="143" text-anchor="end" class="s">the rules</text>
  <!-- Wikidata -->
  <rect class="ext" x="390" y="350" width="360" height="90" rx="8"/>
  <text x="570" y="376" text-anchor="middle" class="t">Wikidata (external, CC0)</text>
  <text x="570" y="398" text-anchor="middle" class="s">SPARQL endpoint query.wikidata.org/sparql</text>
  <text x="570" y="416" text-anchor="middle" class="s">entity search API wbsearchentities</text>
  <text x="570" y="432" text-anchor="middle" class="s">answers cached in .cache/wikidata.json</text>
  <path class="ln" d="M570,290 L570,348"/>
  <text x="580" y="324" class="s">fetched once, then local</text>
  <path class="dl" d="M470,90 C430,200 330,330 400,380"/>
  <text x="384" y="250" text-anchor="end" class="s">search +</text>
  <text x="384" y="265" text-anchor="end" class="s">type check</text>
  <!-- interfaces / reasoner / evaluation -->
  <rect class="ui" x="790" y="160" width="160" height="60" rx="6"/>
  <text x="870" y="185" text-anchor="middle" class="t">Interfaces</text>
  <text x="870" y="203" text-anchor="middle" class="s">Streamlit app, CLI</text>
  <path class="ln" d="M870,90 L870,158"/>
  <rect class="ui" x="790" y="240" width="160" height="60" rx="6"/>
  <text x="870" y="265" text-anchor="middle" class="t">OWL 2 RL reasoner</text>
  <text x="870" y="283" text-anchor="middle" class="s">owlrl + local SPARQL</text>
  <path class="ln" d="M752,265 L788,268"/>
  <rect class="ui" x="10" y="200" width="300" height="80" rx="6"/>
  <text x="160" y="226" text-anchor="middle" class="t">Evaluation</text>
  <text x="160" y="245" text-anchor="middle" class="s">unit tests, 30-case test suite,</text>
  <text x="160" y="261" text-anchor="middle" class="s">FEVER dev set, KRR demonstration</text>
  <path class="dl" d="M160,200 L160,95"/>
</svg>
"""


# -------------------------------------------------------------- helpers
def table(header, rows, cls="") -> str:
    head = "".join(f"<th>{h}</th>" for h in header)  # headers are written in this file (may hold entities)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


class Numbering:
    def __init__(self):
        self.fig = 0
        self.tab = 0

    def figure(self, body: str, caption: str) -> str:
        self.fig += 1
        return f'<figure>{body}<figcaption><b>Figure {self.fig}.</b> {caption}</figcaption></figure>'

    def table(self, caption: str, body: str) -> str:
        self.tab += 1
        return f'<div class="tbl"><div class="tcap"><b>Table {self.tab}.</b> {caption}</div>{body}</div>'


def pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def verdict_span(label: str) -> str:
    colour = {"SUPPORTED": "sup", "CONTRADICTED": "con", "UNVERIFIABLE": "unv",
              "SUPPORTS": "sup", "REFUTES": "con", "NOT ENOUGH INFO": "unv"}.get(label, "")
    return f'<span class="v {colour}">{esc(label)}</span>'


# ---------------------------------------------------------------- build
def build_html() -> str:
    n = Numbering()
    passed_unit, failed_unit = unit_tests()
    tests = read_csv(ROOT / "results" / "test_results.csv")
    tests_passed = sum(t["result"] == "PASS" for t in tests)
    fv = fever()
    demo_pass, demo_fail, demo_queries = krr_demo()
    kb, stats = kb_info()
    a, e = fv["all"], fv["ext"]
    rels = sorted(kb.relations.values(), key=lambda r: r.name)
    figures = REPORT / "figures"

    def img(name: str, width: str = "100%") -> str:
        path = figures / name
        return f'<img src="{path.as_uri()}" style="width:{width}">' if path.exists() else "<p>[screenshot missing]</p>"

    # ---- tables
    # Tables are numbered in the order they are created, so create them in document order.
    rel_rows = []
    for r in rels:
        axioms = []
        if r.chain_via is not None:
            via = str(r.chain_via).split("#")[-1]
            axioms.append("transitive" if via == r.name else f"chain (fc:{r.name} fc:{via})")
        if r.inverse_via is not None:
            axioms.append("sub-property of inverse(fc:locatedIn)")
        rel_rows.append([f"<code>fc:{esc(r.name)}</code>", esc(r.label),
                         f"{esc(r.domain.split('#')[-1])} &rarr; {esc(r.range.split('#')[-1])}",
                         ", ".join(f"<code>wdt:{p}</code>" for p in r.pids),
                         "closed" if r.closed_world else "open", esc("; ".join(axioms)) or "&ndash;"])
    rel_table = n.table("Relations of the ontology, their Wikidata properties and the axioms that drive the rules.",
                        table(["Relation", "Label", "Domain &rarr; range", "Wikidata", "World", "Axioms"], rel_rows, "small"))
    stats_table = n.table("Size of the knowledge base after the experiments.",
                          table(["Item", "Count"], [[esc(k), str(v)] for k, v in stats.items()], "small"))

    formal = {
        "R1": "claim(s,p,o) &and; P(s,o) &#8866; SUPPORTED",
        "R2": "claim(s,p,o) &and; closedWorld(p) &and; &exist;v P(s,v) &and; &forall;v (P(s,v) &rarr; v &ne; o) &#8866; CONTRADICTED",
        "R3": "p &#8728; t &#8849; p, t transitive: P(s,v) &and; t<sup>+</sup>(v,o) &#8866; p(s,o) &#8866; SUPPORTED",
        "R4": "claim(s,birth,b) &and; claim(s,death,d) &and; (d &lt; b &or; d &minus; b &gt; 122) &#8866; CONTRADICTED",
        "R5": "claim(s,p,o) at time t &and; lifespan(s)=[b,d] &and; (t &lt; b &or; t &gt; d) &#8866; CONTRADICTED",
        "R6": "capital &#8849; locatedIn<sup>&minus;</sup>: claim(c,capital,x) &and; &not;locatedIn*(x,c) &#8866; CONTRADICTED",
        "R7": "no entity &or; no stored value &or; (&not;closedWorld(p) &and; no match) &#8866; UNVERIFIABLE",
        "R8": "compare(d<sub>1</sub>, d<sub>2</sub>) at min(precision(d<sub>1</sub>), precision(d<sub>2</sub>))",
        "R9": "verdict(&not;&phi;) = flip(verdict(&phi;)); UNVERIFIABLE stays",
    }
    examples = {
        "R1": ("Albert Einstein was born in Ulm.", "SUPPORTED"),
        "R2": ("Albert Einstein died in 1965.", "CONTRADICTED"),
        "R3": ("Albert Einstein was born in Germany.", "SUPPORTED"),
        "R4": ("Zorblax Quintavius was born in 1950 and died in 1940.", "CONTRADICTED"),
        "R5": ("Albert Einstein married Mileva Maric in 1960.", "CONTRADICTED"),
        "R6": ("Berlin is the capital of France.", "CONTRADICTED"),
        "R7": ("Albert Einstein was a chemist.", "UNVERIFIABLE"),
        "R8": ("Albert Einstein was born in the 1870s.", "SUPPORTED"),
        "R9": ("Albert Einstein was not born in Ulm.", "CONTRADICTED"),
    }
    rule_rows = [[f"<b>{k}</b>", esc(RULES[k].split(":")[0]), f'<span class="math">{formal[k]}</span>',
                  esc(examples[k][0]), verdict_span(examples[k][1])] for k in RULES]
    rule_table = n.table("The nine rules: name, formal reading, example and verdict.",
                         table(["Rule", "Name", "Formal reading", "Example", "Verdict"], rule_rows, "small"))

    tech_table = n.table("Technologies and why they were chosen.", table(["Technology", "Used for", "Why"], [
        ["Python 3.11+", "all code", "rich libraries for RDF, web apps and testing"],
        ["RDF 1.1 + Turtle, RDFLib 7", "knowledge base files and in-memory graphs", "same data model as Wikidata; readable files"],
        ["OWL 2 (RL profile), owlrl", "ontology axioms; materialising entailments", "transitivity, property chains, inverses"],
        ["SPARQL 1.1", "queries to Wikidata and to the local graph", "standard query language for RDF"],
        ["Wikidata Query Service + search API", "facts and entity linking", "large, free (CC0), structured, multilingual"],
        ["Streamlit", "web interface", "a working UI in about 60 lines of Python"],
        ["pytest, Playwright + Edge", "tests; screenshots and this PDF", "repeatable evidence"],
    ], "small"))

    modules = [("factchecker/extractor.py", "text &rarr; claims: sentence patterns, dates, negation, pronouns"),
               ("factchecker/dates.py", "dates with precision; parsing text and Wikidata dates; rule R8"),
               ("factchecker/linker.py", "names &rarr; Wikidata items with type checks and exact-match ranking"),
               ("factchecker/wikidata.py", "SPARQL and search HTTP client with retry, rate-limit handling and cache"),
               ("factchecker/kb.py", "RDF knowledge base; reads the ontology's axioms; fetch, reach, record"),
               ("factchecker/rules.py", "rules R1&ndash;R9 with explanations and evidence"),
               ("factchecker/pipeline.py", "runs extraction, linking, rules and recording in order"),
               ("app.py", "Streamlit web interface"), ("evaluate.py", "FEVER evaluation and metrics"),
               ("run_test_cases.py", "hand-written test suite"), ("demo_krr.py", "KRR demonstration (queries, rules)"),
               ("build_kb.py", "preload countries and capitals")]
    module_table = n.table("Modules, their responsibility and size (non-blank lines).",
                           table(["File", "Responsibility", "Lines"],
                                 [[f"<code>{m}</code>", d, str(loc(m))] for m, d in modules], "small"))

    test_rows = [[esc(t["id"]), esc(t["category"]), esc(t["input"]) or "<i>(empty)</i>", verdict_span(t["expected"]),
                  verdict_span(t["actual"]), esc(t["rules_fired"]) or "&ndash;", esc(t["result"])] for t in tests]
    test_table = n.table(f"Hand-written test suite against live Wikidata ({tests_passed}/{len(tests)} passed).",
                         table(["ID", "Category", "Input", "Expected", "Actual", "Rules fired", "Result"],
                               test_rows, "small"))

    def metric_rows(m):
        rows = [[verdict_span(lbl), f"{p:.3f}", f"{r:.3f}", f"{f:.3f}", str(s)] for lbl, (p, r, f, s) in m["per"].items()]
        rows.append(["<b>Macro average</b>", "", "", f"<b>{m['macro_f1']:.3f}</b>", str(m["n"])])
        return rows

    fever_table = n.table(
        f"FEVER results on {a['n']} sampled in-domain claims (left: all; right: the {fv['n_ext']} claims with at least one extracted triple).",
        '<div class="two">' + table(["Gold label", "Precision", "Recall", "F1", "Support"], metric_rows(a), "small")
        + table(["Gold label", "Precision", "Recall", "F1", "Support"], metric_rows(e), "small") + "</div>")
    conf_rows = [[verdict_span(g)] + [str(a["confusion"][(g, p)]) for p in LABELS] for g in LABELS]
    conf_table = n.table("Confusion matrix on all sampled claims (rows: FEVER gold label; columns: prediction).",
                         table(["Gold \\ Predicted"] + [esc(x) for x in LABELS], conf_rows, "small center"))
    rule_use = sorted(fv["rules"].items(), key=lambda kv: -kv[1])
    rule_use_table = n.table("How often each rule fired on the FEVER sample.",
                             table(["Rule"] + [k for k, _ in rule_use], [["Count"] + [str(v) for _, v in rule_use]],
                                   "small center"))

    def examples_of(rows, k=3):
        return "".join(f"<li>&ldquo;{esc(r['claim'])}&rdquo; &mdash; gold {verdict_span(r['gold'])}, predicted "
                       f"{verdict_span(r['predicted'])}{(' (' + esc(r['triples']) + ')') if r['triples'] else ''}</li>"
                       for r in rows[:k])

    err_table = n.table(f"Error categories on the FEVER sample ({fv['n_err']} errors).", table(
        ["Category", "Errors", "Share of errors"],
        [["No triple extracted (the claim's wording is outside the patterns)", str(len(fv["err_noparse"])),
          pct(len(fv["err_noparse"]) / max(fv["n_err"], 1))],
         ["FEVER says NOT ENOUGH INFO, but Wikidata decided the claim", str(len(fv["err_nei"])),
          pct(len(fv["err_nei"]) / max(fv["n_err"], 1))],
         ["Triple extracted, verdict differs from a SUPPORTS/REFUTES label", str(len(fv["err_wrong"])),
          pct(len(fv["err_wrong"]) / max(fv["n_err"], 1))]], "small"))

    arch_fig = n.figure(ARCHITECTURE_SVG, "System architecture. Solid arrows: main data flow; dashed: lookups.")
    app_fig = n.figure(img("app_results.png"), "Web interface after checking an LLM-style paragraph: counts per verdict "
                       "and one expandable row per claim. Rules and knowledge-base size are listed on the left.")
    detail_fig = n.figure(img("app_claim_detail.png", "92%"), "One claim opened: the triple, the linked Wikidata items, "
                          "the rules that fired (R3), the explanation and the evidence, including the derived fact.")
    capital_fig = n.figure(img("app_claim_capital.png", "92%"), "Capital consistency (R6) together with the closed-world "
                           "mismatch (R2) on &ldquo;Berlin is the capital of France&rdquo;.")
    cli_fig = n.figure(f"<pre>{esc(cli_example())}</pre>", "Command-line interface on the same kind of input.")

    members = "".join(f"<tr><td>{esc(nm)}</td><td>{esc(reg)}</td></tr>" for nm, reg in MEMBERS)
    toc = "".join(f"<li>{s}</li>" for s in [
        "Abstract", "1&nbsp; Introduction", "2&nbsp; Related Work and Background", "3&nbsp; Knowledge Representation Design",
        "4&nbsp; Rules and Reasoning Mechanism", "5&nbsp; System Architecture and Implementation", "6&nbsp; Results and Testing",
        "7&nbsp; Limitations and Future Improvements", "8&nbsp; Conclusion", "References", "Appendix A&nbsp; Use of AI tools",
        "Appendix B&nbsp; How to run the project"])

    base_label, base_acc = fv["baseline"]

    body = f"""
<section class="title">
  <div class="course">{esc(COURSE)}<br>Semester Project Report</div>
  <h1>{esc(TITLE)}</h1>
  <div class="subtitle">{esc(SUBTITLE)}</div>
  <div class="group">{esc(GROUP)}</div>
  <table class="members"><thead><tr><th>Student</th><th>Registration no.</th></tr></thead><tbody>{members}</tbody></table>
  <div class="meta">Instructor: {esc(INSTRUCTOR)}<br>Submitted: {date.today():%B %Y}<br>Code: {esc(REPO)}</div>
</section>

<section class="toc"><h2 class="nonum">Contents</h2><ol>{toc}</ol></section>

<h2 class="nonum">Abstract</h2>
<p>Large language models (LLMs) write fluent text that can contain false statements of fact, often called
hallucinations. We built a fact-checker that reads an LLM-generated paragraph, extracts its factual claims about
people and places as subject&ndash;relation&ndash;value triples, grounds them in Wikidata through its public SPARQL
endpoint, and judges each claim with nine explicit rules. The relations are declared in an OWL ontology whose
axioms (closed-world annotations, property chains over transitive relations and an inverse sub-property) decide how
the rules behave. Every claim is labelled <i>SUPPORTED</i>, <i>CONTRADICTED</i> or <i>UNVERIFIABLE</i> together
with the Wikidata evidence and the rules that fired. The system passes {passed_unit} offline unit tests and
{tests_passed} of {len(tests)} hand-written test cases against live Wikidata. On a random sample of {a['n']}
in-domain claims from the FEVER development set it reaches an accuracy of {pct(a['acc'])} (majority-class baseline
{pct(base_acc)}), and {pct(e['acc'])} on the {fv['n_ext']} claims from which it extracted at least one triple.
The main error sources are claims whose wording the extractor does not cover and claims that FEVER, judging only
from Wikipedia text, marks as unverifiable while Wikidata can decide them.</p>

<h2>1&nbsp; Introduction</h2>
<h3>1.1&nbsp; Background</h3>
<p>LLMs are now used to draft answers, summaries and articles. Their output reads well but is produced by
predicting likely text, not by consulting a source, so it can state wrong dates, places or relationships with full
confidence [3]. Checking such statements by hand is slow. Structured knowledge bases such as Wikidata [2] already
hold many of these facts in machine-readable form, which makes automatic checking possible.</p>
<h3>1.2&nbsp; Problem statement</h3>
<p>Given a paragraph produced by an LLM, decide for each factual claim about a person or a place whether a
trusted structured knowledge base supports it, contradicts it, or does not contain enough information, and show
the evidence and the reasoning behind each decision.</p>
<h3>1.3&nbsp; Motivation and relevance to KRR</h3>
<p>A fact-checker is only useful if its verdicts can be trusted and inspected. Knowledge representation and reasoning
gives exactly that: claims become triples in the same data model as the knowledge base, the meaning of each relation
is written down in an ontology, and verdicts follow from named rules that can be read, tested and explained. The
problem also needs typical KRR distinctions: the difference between the closed-world and open-world assumptions
(is a missing fact false or unknown?), transitive reasoning (born in Ulm implies born in Germany), consistency
constraints (a person dies after being born) and negation.</p>
<h3>1.4&nbsp; Objectives</h3>
<ol>
<li>Represent the people-and-places domain as an OWL ontology mapped to Wikidata properties.</li>
<li>Extract claims from free text as triples, including dates of mixed precision and negated claims.</li>
<li>Implement at least five reasoning rules that judge claims and explain every verdict with evidence.</li>
<li>Provide a working interface (web app and command line) and a local, queryable knowledge base.</li>
<li>Evaluate the system with unit tests, a hand-written test suite and the public FEVER dataset [1].</li>
</ol>
<h3>1.5&nbsp; Intended users, scope and limitations</h3>
<p>Intended users are students, journalists and developers who want to check LLM output quickly, and teachers who want to
show why an answer is wrong. The scope is deliberately narrow: English sentences about people (birth and death dates
and places, occupation, spouse, citizenship) and places (capital, located in), nine relations in total. Claims of
other kinds are ignored rather than guessed. Section 7 lists the limitations.</p>

<h2>2&nbsp; Related Work and Background</h2>
<h3>2.1&nbsp; Automated fact-checking</h3>
<p>Automated fact-checking is usually split into finding check-worthy claims, retrieving evidence and predicting a
verdict [4]. ClaimBuster [5] scores sentences for check-worthiness. The FEVER shared task [1] provides 185,445
claims written from Wikipedia and labelled SUPPORTS, REFUTES or NOT ENOUGH INFO, the same three outcomes our system
produces; most FEVER systems retrieve Wikipedia sentences and classify them with neural models, which are accurate
but hard to explain.</p>
<h3>2.2&nbsp; Fact-checking with knowledge graphs</h3>
<p>Ciampaglia et al. [6] showed that the truth of a simple statement can be estimated from paths between its
subject and object in a knowledge graph. Our rule R3 is a symbolic version of this idea restricted to paths along
one transitive relation, so its answers are exact and explainable rather than scored.</p>
<h3>2.3&nbsp; Hallucination and factuality of LLM output</h3>
<p>Ji et al. [3] survey hallucination in natural-language generation. FActScore [7] splits long LLM answers into
atomic facts and checks each against a knowledge source, the same decomposition our extractor performs with
triples.</p>
<h3>2.4&nbsp; KRR techniques and tools used</h3>
<p>We use RDF [8] as the data model, OWL 2 [9] for the ontology (its RL profile allows rule-based materialisation
of entailments), SPARQL 1.1 [10] for queries, and Wikidata [2] as the knowledge source. The closed-world assumption
treats every fact not in the database as false [11]; Wikidata and OWL follow the open-world assumption. Our ontology
marks per relation which assumption applies (Section 3.2). Implementation uses RDFLib, owlrl and Streamlit [12].</p>

<h2>3&nbsp; Knowledge Representation Design</h2>
<h3>3.1&nbsp; Choice of representation</h3>
<p>We chose RDF triples with an OWL ontology rather than Prolog facts or a property graph because the knowledge
source, Wikidata, is itself an RDF graph: a fetched fact can be stored unchanged
(<code>wd:Q937 wdt:P19 wd:Q3012</code>, &ldquo;Einstein&rsquo;s place of birth is Ulm&rdquo;), the
ontology can state that our relation <code>fc:birthPlace</code> is equivalent to <code>wdt:P19</code>, and
the same SPARQL language queries both. OWL also has ready-made constructs for what the domain needs:
transitive properties, property chains and inverse properties.</p>
<h3>3.2&nbsp; Ontology</h3>
<p>The ontology (<code>kb/ontology.ttl</code>, {stats['ontology triples']} triples) defines the classes Person,
Place, Country and City (subclasses of Place) and Occupation, plus the classes Claim and Verdict used to record
results. Table 1 lists the {stats['relations']} relations that can be checked. Three kinds of axioms carry the
reasoning: the annotation <code>fc:closedWorld</code> says whether a different value contradicts a claim (R2) or only
leaves it unverifiable (R7); <code>owl:propertyChainAxiom</code> lets a value match through a transitive relation
(R3); and <code>fc:capital rdfs:subPropertyOf [owl:inverseOf fc:locatedIn]</code> states that a capital lies in its
country (R6). Wikidata&rsquo;s <code>P131</code> (located in) and <code>P17</code> (country) are declared
sub-properties of the transitive <code>fc:locatedIn</code>, and <code>P279</code> (subclass of) of
<code>fc:broaderClass</code>.</p>
{rel_table}
<pre class="ttl">{esc(turtle_block("fc:birthPlace"))}

{esc(turtle_block("fc:capital"))}</pre>
<p class="caption">Listing 1. Two relations as written in <code>kb/ontology.ttl</code>.</p>
<h3>3.3&nbsp; Facts</h3>
<p>Facts live in <code>kb/facts.ttl</code>. They are downloaded from Wikidata the first time a claim needs them and
read locally afterwards; the triple <code>wd:Q937 fc:fetched wdt:P569</code> records that a property was already
downloaded, so an empty answer means &ldquo;Wikidata has no value&rdquo; rather than &ldquo;not yet asked&rdquo;.
Dates keep their precision through their datatype: <code>xsd:date</code> (day), <code>xsd:gYearMonth</code>,
<code>xsd:gYear</code>, or <code>fc:decade</code>/<code>fc:century</code>. Facts derived by the reasoner, such as
<code>wd:Q3012 fc:locatedIn wd:Q183</code> (Ulm lies in Germany), are stored too, so a conclusion is computed
once. A preloading script adds every current sovereign state with its capital. Table 2 gives the size of the
knowledge base after the experiments.</p>
{stats_table}
<h3>3.4&nbsp; Claims as reified statements</h3>
<p>Every checked claim becomes a node in <code>kb/claims.ttl</code> with its subject (as written and as linked),
relation, value, source sentence, verdict, explanation, the rules that fired and whether it was negated. This turns
the system&rsquo;s own conclusions into knowledge that can be queried, e.g. &ldquo;all contradicted claims and the
rule responsible&rdquo; (query Q6 in Section 6.3).</p>

<h2>4&nbsp; Rules and Reasoning Mechanism</h2>
<h3>4.1&nbsp; Order of reasoning</h3>
<ol>
<li><b>Link</b> the subject to a Wikidata item of the class the ontology expects (a human for people, an item with
coordinates for places). No item &rarr; R7.</li>
<li><b>Retrieve</b> the stored values of the relation&rsquo;s Wikidata properties (from the local KB, else Wikidata).</li>
<li><b>Match</b>: dates with R8 then R1/R2; items with R6 (if declared), then R1, then R3, then R2 or R7.</li>
<li><b>Negate</b> the verdict with R9 if the claim says &ldquo;not&rdquo; or &ldquo;never&rdquo;.</li>
<li><b>Temporal rules</b> R4 and R5 compare all claims about the same person in the paragraph.</li>
<li><b>Record</b> the claim, verdict and rules in <code>claims.ttl</code>.</li>
</ol>
<h3>4.2&nbsp; The rules</h3>
{rule_table}
<p>R1&ndash;R3 and R6&ndash;R7 are not hard-coded per relation: <code>kb.py</code> reads the axioms of Section 3.2
when it starts, so adding <code>fc:closedWorld true</code> or a property chain to a relation changes how its claims
are judged without changing Python code. Transitive closure (R3, R6) is computed with a SPARQL property path such
as <code>wd:Q3012 (wdt:P131|wdt:P17)* wd:Q183</code>, one query per start node, which keeps Wikidata&rsquo;s query
planner walking forwards from a fixed item.</p>
<h3>4.3&nbsp; OWL 2 RL reasoning over the local knowledge base</h3>
<p>The same axioms can be applied by a general reasoner. <code>python -m factchecker --query
queries/q7_local_inferred_birthplaces.rq --reason</code> loads ontology, facts and claims, materialises their OWL 2
RL closure with owlrl, and then asks for every <code>fc:birthPlace</code>. Only <code>wdt:P19</code> (Ulm) is stored
for Einstein; the reasoner derives <code>fc:birthPlace</code> Ulm from the equivalence axiom and Germany (and the
region in between) from the property chain and the derived <code>fc:locatedIn</code> facts.</p>
<h3>4.4&nbsp; Worked example</h3>
<p>For &ldquo;Albert Einstein was born in Germany.&rdquo; the extractor produces the triple
<code>(Albert Einstein, birthPlace, Germany)</code>. The linker maps the subject to Q937 (an instance of human) and
the value to Q183. The knowledge base returns the stored place of birth Ulm (Q3012). R1 does not apply (Ulm &ne;
Germany). Because <code>fc:birthPlace</code> has the chain axiom <code>(fc:birthPlace fc:locatedIn)</code>, R3 asks
whether Ulm reaches Germany through <code>P131</code>/<code>P17</code>; it does, so the claim is SUPPORTED with the
evidence &ldquo;Ulm &ndash; located in &ndash; Germany&rdquo;, which is stored as a derived fact (Figure 3).</p>
<h3>4.5&nbsp; Missing facts, invalid input and conflicting information</h3>
<ul>
<li><b>Missing facts:</b> an unknown entity or an empty property gives UNVERIFIABLE (R7), never CONTRADICTED.</li>
<li><b>Invalid input:</b> empty text, gibberish and opinions produce no claim (test cases T18&ndash;T20).</li>
<li><b>Sentences about someone else</b> (&ldquo;Stomp the Yard stars an actress born in San Diego&rdquo;) produce
no claim rather than a wrong one (T28).</li>
<li><b>Conflicting information</b> inside the paragraph (born 1950, died 1940) is caught by R4 even for people
Wikidata does not know; a true fact with an impossible date (married after death) by R5.</li>
<li><b>Conflicting values in Wikidata</b> (several recorded birth dates) are all kept; a claim matching any
non-deprecated value is supported.</li>
<li><b>Network failures</b> are retried; a query that hits Wikidata&rsquo;s time limit yields UNVERIFIABLE with
the reason, and cached answers keep working offline.</li>
</ul>

<h2>5&nbsp; System Architecture and Implementation</h2>
<h3>5.1&nbsp; Architecture</h3>
<p>Figure 1 shows the components. Text flows left to right through extraction, linking and the rule engine; the rule
engine asks the knowledge base, which answers from its files or fetches from Wikidata once.</p>
{arch_fig}
<h3>5.2&nbsp; Technologies</h3>
{tech_table}
<h3>5.3&nbsp; Modules</h3>
{module_table}
<h3>5.4&nbsp; Implementation details</h3>
<p><b>Claim extraction.</b> Sentences are split (keeping initials such as &ldquo;Albert S. Ruddy&rdquo; intact);
brackets and appositives (&ldquo;, whose full name is &hellip;,&rdquo;) are removed; a leading date phrase
(&ldquo;On August 19, 1945, &hellip;&rdquo; or &ldquo;1990 was the year &hellip;&rdquo;) is set aside. The subject must
be the name at the start of the sentence, or a pronoun that refers to the last person mentioned; only auxiliaries,
negations and capitalised adjectives may stand between it and the verb. Trigger words (born, died, married, citizen
of, was a, &hellip;) split the sentence into segments, each yielding at most one date and one place. Dates are read
with their precision: day, month, year, decade (&ldquo;the 1970s&rdquo;), century, BC years, and month or day without a
year. Comparisons (&ldquo;born after 150 BC&rdquo;) are not read as dates.</p>
<p><b>Entity linking.</b> The Wikidata search API returns up to seven candidates; a SPARQL query keeps those of the
expected type, exact label or alias matches are ranked first, and up to three readings of an ambiguous value are
tried (e.g. several places called Princeton).</p>
<p><b>Wikidata access.</b> Requests carry a descriptive User-Agent as Wikimedia asks, are retried on rate limits and
server errors, and are cached by query text. Dates are fetched with their precision and rank
(<code>p:/psv:/wikibase:timePrecision</code>), skipping deprecated statements.</p>
<h3>5.5&nbsp; User interfaces</h3>
<p>The Streamlit app (Figures 2&ndash;4) takes a paragraph and shows one row per claim, coloured by verdict and
expandable to the triple, the linked Wikidata items with links, the rules fired, the explanation and the evidence.
The command-line interface (Figure 5) prints the same information and can run SPARQL files against the local knowledge
base, optionally after OWL 2 RL reasoning.</p>
{app_fig}
{detail_fig}
{capital_fig}
{cli_fig}

<h2>6&nbsp; Results and Testing</h2>
<h3>6.1&nbsp; Unit tests</h3>
<p>{passed_unit} pytest tests run without internet{'' if not failed_unit else f' ({failed_unit} failed)'}: extraction
patterns, date handling and every rule against a small fake knowledge base that mirrors Wikidata, plus a test that
the ontology&rsquo;s axioms are read correctly.</p>
<h3>6.2&nbsp; Hand-written test suite</h3>
<p>Table 6 lists {len(tests)} cases run against live Wikidata, covering normal cases, reasoning, contradictions, open-world
cases, missing entities, conflicting information, negation, date forms, wrong subjects and invalid input. For each
case the expected overall verdict was written before running, and where a specific rule should fire it is checked
too. {tests_passed} of {len(tests)} pass.</p>
{test_table}
<h3>6.3&nbsp; Knowledge base and reasoning demonstration</h3>
<p><code>python demo_krr.py</code> writes <code>results/krr_demo.md</code>: example classes, relations and stored and
derived triples; {demo_queries} SPARQL queries (five on Wikidata, two on the local knowledge base, one of them after
OWL 2 RL reasoning), each with its expected and actual result; and one worked example per rule, of which
{demo_pass} of {demo_pass + demo_fail} give the expected verdict with the expected rule.</p>
<h3>6.4&nbsp; Evaluation on FEVER</h3>
<p><b>Setup.</b> From the {fv['n_dev']:,} claims of FEVER&rsquo;s labelled development set we kept those mentioning born, died,
capital, citizen, married or located ({fv['n_domain']:,} claims) and drew a random sample of {a['n']} (seed 42). A claim is
predicted REFUTES if any of its triples is CONTRADICTED, SUPPORTS if all are SUPPORTED, and NOT ENOUGH INFO otherwise,
including when no triple was extracted ({fv['n_none']} of {a['n']} claims).</p>
<p><b>Results.</b> Accuracy is {pct(a['acc'])} on all sampled claims (macro F1 {a['macro_f1']:.3f}), against
{pct(base_acc)} for always predicting the most frequent label ({esc(base_label)}). On the {fv['n_ext']} claims with at
least one extracted triple, accuracy is {pct(e['acc'])} (macro F1 {e['macro_f1']:.3f}). Precision for REFUTES is
{a['per']['REFUTES'][0]:.3f} and for SUPPORTS {a['per']['SUPPORTS'][0]:.3f}: when the system commits to a verdict it is
usually right, and most errors are abstentions (Tables 7&ndash;9).</p>
{fever_table}
{conf_table}
{rule_use_table}
<h3>6.5&nbsp; Error analysis</h3>
{err_table}
<p><b>No triple extracted.</b> The claim is worded in a way the patterns do not cover, so the system abstains, e.g.</p>
<ul>{examples_of(fv['err_noparse'])}</ul>
<p><b>FEVER says NOT ENOUGH INFO but Wikidata decides.</b> FEVER labels are relative to the Wikipedia sentences
its annotators had; Wikidata often holds the fact anyway, so our verdict can be correct in the world but counted as
an error, e.g.</p>
<ul>{examples_of(fv['err_nei'])}</ul>
<p><b>Different verdict on a decided claim.</b> Typical causes are linking to the wrong person with the same name,
details the triple does not capture (a weekday, &ldquo;only&rdquo;, &ldquo;in a hospital&rdquo;) and missing values in
Wikidata, e.g.</p>
<ul>{examples_of(fv['err_wrong'])}</ul>
<h3>6.6&nbsp; Discussion</h3>
<p>The results match the design: the system abstains when it cannot parse or cannot find evidence, and its committed
verdicts come with evidence a person can check in one click. Its accuracy is limited mainly by coverage of the
extractor, not by the reasoning, which is why better extraction is the first item in Section 7. A neural FEVER
system would score higher on FEVER, but could not show which fact and which rule produced its verdict.</p>

<h2>7&nbsp; Limitations and Future Improvements</h2>
<ul>
<li><b>Extraction coverage.</b> Patterns handle simple sentences only. An LLM could translate free text into the same
triples (constrained to the ontology&rsquo;s relations), with the rules unchanged.</li>
<li><b>Entity disambiguation.</b> The most likely item of the right type is chosen; context (other names in the
paragraph, dates) could choose better.</li>
<li><b>Time-dependent facts.</b> Places are judged by today&rsquo;s borders (Ulm in 1879 was in the Kingdom of
W&uuml;rttemberg); Wikidata&rsquo;s start/end-time qualifiers could be used.</li>
<li><b>Richer claims.</b> Weekdays, comparisons (&ldquo;born after&rdquo;), counts (&ldquo;married twice&rdquo;) and
&ldquo;only&rdquo; are not checked yet.</li>
<li><b>Knowledge base errors.</b> Wikidata can be wrong or incomplete; a second source (e.g. DBpedia) could be
consulted when Wikidata has no value.</li>
<li><b>Scope.</b> More relations (awards, education, works) only need ontology entries and patterns.</li>
</ul>

<h2>8&nbsp; Conclusion</h2>
<p>We built a working fact-checker for LLM output that combines an OWL ontology, a growing RDF knowledge base grounded
in Wikidata, SPARQL queries and nine explicit rules. It demonstrates core KRR ideas in a practical setting: a
structured representation shared with a public knowledge graph, closed- versus open-world reasoning per relation,
transitive and property-chain inference, consistency constraints, temporal reasoning, negation and explainable
conclusions. It passes its unit tests and {tests_passed} of {len(tests)} test cases, and reaches {pct(a['acc'])}
accuracy on a FEVER sample ({pct(e['acc'])} where it extracts a claim), with every verdict traceable to evidence.</p>

<h2 class="nonum">References</h2>
<ol class="refs">
<li>J. Thorne, A. Vlachos, C. Christodoulopoulos, A. Mittal. FEVER: a large-scale dataset for Fact Extraction and
VERification. <i>Proc. NAACL-HLT</i>, 2018. Data: https://fever.ai/dataset/fever.html (CC BY-SA 3.0).</li>
<li>D. Vrande&#269;i&#263;, M. Kr&ouml;tzsch. Wikidata: a free collaborative knowledgebase. <i>Communications of the
ACM</i> 57(10):78&ndash;85, 2014. Data: https://www.wikidata.org (CC0).</li>
<li>Z. Ji et al. Survey of hallucination in natural language generation. <i>ACM Computing Surveys</i> 55(12), 2023.</li>
<li>Z. Guo, M. Schlichtkrull, A. Vlachos. A survey on automated fact-checking. <i>Transactions of the ACL</i>
10:178&ndash;206, 2022.</li>
<li>N. Hassan, F. Arslan, C. Li, M. Tremayne. Toward automated fact-checking: detecting check-worthy factual claims by
ClaimBuster. <i>Proc. KDD</i>, 2017.</li>
<li>G. L. Ciampaglia et al. Computational fact checking from knowledge networks. <i>PLoS ONE</i> 10(6), 2015.</li>
<li>S. Min et al. FActScore: fine-grained atomic evaluation of factual precision in long form text generation.
<i>Proc. EMNLP</i>, 2023.</li>
<li>W3C. RDF 1.1 Concepts and Abstract Syntax. W3C Recommendation, 2014.</li>
<li>W3C. OWL 2 Web Ontology Language Profiles (Second Edition). W3C Recommendation, 2012.</li>
<li>W3C. SPARQL 1.1 Query Language. W3C Recommendation, 2013.</li>
<li>R. Reiter. On closed world data bases. In H. Gallaire, J. Minker (eds.), <i>Logic and Data Bases</i>,
pp. 55&ndash;76. Plenum, 1978.</li>
<li>Software: RDFLib (https://rdflib.dev), owlrl (https://github.com/RDFLib/OWL-RL), Streamlit
(https://streamlit.io), Wikidata Query Service (https://query.wikidata.org), pytest, Playwright.</li>
</ol>

<h2 class="nonum">Appendix A&nbsp; Use of AI tools</h2>
<p>An AI assistant (Claude, by Anthropic) was used to generate the initial code, tests, the demonstration scripts and
a first draft of this report. The group reviewed, ran and tested the code; all results reported here come from running
it (Section 6). This is acknowledged as required by Section 5 of the project brief.</p>

<h2 class="nonum">Appendix B&nbsp; How to run the project</h2>
<pre>git clone {esc(REPO)}.git
cd llm-fact-checker
python -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
streamlit run app.py                                   # web app
python -m factchecker "Paris is the capital of France."  # command line
python -m pytest                                       # unit tests
python run_test_cases.py                               # test suite (live Wikidata)
python demo_krr.py                                     # KRR demonstration
python evaluate.py data/shared_task_dev.jsonl --limit 300   # FEVER (see data/README.md)</pre>
"""
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{esc(TITLE)}</title>
<style>{CSS}</style></head><body>{body}</body></html>"""


CSS = """
@page { size: A4; margin: 22mm 20mm 20mm 20mm; }
body { font-family: Cambria, "Times New Roman", serif; font-size: 11pt; line-height: 1.45; color: #111; }
h1 { font-size: 24pt; margin: 0.6em 0 0.2em; }
h2 { font-size: 15pt; margin: 1.4em 0 0.4em; border-bottom: 1px solid #999; padding-bottom: 2px; break-after: avoid; }
h3 { font-size: 12pt; margin: 1.1em 0 0.3em; break-after: avoid; }
p { margin: 0.35em 0 0.6em; text-align: justify; }
code { font-family: Consolas, monospace; font-size: 9.5pt; }
pre { font-family: Consolas, monospace; font-size: 8.6pt; background: #f6f6f6; border: 1px solid #ddd;
      padding: 8px 10px; white-space: pre-wrap; break-inside: avoid; }
pre.ttl { font-size: 8.4pt; }
.caption { font-size: 9.5pt; text-align: center; margin-top: -0.3em; }
section.title { height: 250mm; display: flex; flex-direction: column; justify-content: center; text-align: center;
                break-after: page; }
section.title .course { font-size: 12pt; letter-spacing: 0.04em; text-transform: uppercase; color: #333; }
section.title .subtitle { font-size: 13pt; color: #333; margin: 0 10% 2em; }
section.title .group { font-size: 13pt; font-weight: bold; margin-bottom: 0.6em; }
table.members { margin: 0 auto 2em; border-collapse: collapse; font-size: 11.5pt; }
table.members th, table.members td { border: 1px solid #999; padding: 5px 16px; }
section.title .meta { font-size: 11pt; line-height: 1.7; }
section.toc { break-after: page; }
section.toc ol { list-style: none; padding-left: 0; font-size: 11.5pt; line-height: 1.9; }
.tbl { margin: 0.8em 0 1em; break-inside: avoid; }
.tcap { font-size: 9.5pt; margin-bottom: 4px; }
table { border-collapse: collapse; width: 100%; font-size: 9.5pt; }
th, td { border: 1px solid #bbb; padding: 3px 6px; vertical-align: top; text-align: left; }
th { background: #eee; }
table.small { font-size: 8.6pt; }
table.center td, table.center th { text-align: center; }
.two { display: flex; gap: 12px; }
.two table { width: 50%; }
figure { margin: 1em 0; text-align: center; break-inside: avoid; }
figure img { border: 1px solid #ccc; }
figcaption { font-size: 9.5pt; margin-top: 4px; }
figure pre { text-align: left; }
.v { font-family: "Segoe UI", Arial, sans-serif; font-size: 7.8pt; font-weight: 600; padding: 1px 4px; border-radius: 3px; }
.v.sup { background: #e3f2e3; color: #1f5f1f; }
.v.con { background: #f8e1e1; color: #8a1c1c; }
.v.unv { background: #fbf0d9; color: #7a5300; }
.math { font-family: "Cambria Math", Cambria, serif; font-size: 8.8pt; }
ol.refs li { margin-bottom: 0.35em; font-size: 10pt; }
"""


def main() -> None:
    html_text = build_html()
    out_html = REPORT / "report.html"
    out_html.write_text(html_text, encoding="utf-8")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.goto(out_html.as_uri(), wait_until="load")
        page.pdf(path=str(REPORT / "report.pdf"), format="A4", print_background=True,
                 margin={"top": "22mm", "bottom": "20mm", "left": "20mm", "right": "20mm"},
                 display_header_footer=True, header_template="<span></span>",
                 footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#666;">'
                                 '<span class="pageNumber"></span></div>')
        browser.close()
    print(f"Wrote {out_html.relative_to(ROOT)} and report/report.pdf")


if __name__ == "__main__":
    main()
