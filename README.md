# LLM Hallucination Fact-Checker

Knowledge Representation and Reasoning (CS-348) semester project, Group 7.

Paste a paragraph written by an LLM. The system extracts its factual claims as
triples, checks each one against **Wikidata** through its public SPARQL endpoint,
and applies **logical rules** to label every claim **SUPPORTED**,
**CONTRADICTED** or **UNVERIFIABLE**, with the evidence and the rules that fired.

The domain is kept narrow on purpose: **people and places**.

## How it works

```
paragraph
   │  factchecker/extractor.py   sentence patterns -> (subject, relation, value) triples
   ▼
claims ── factchecker/linker.py   "Einstein" -> wd:Q937 (type-checked: human / place)
   │
   ▼
factchecker/kb.py   knowledge base in RDF: kb/ontology.ttl + kb/facts.ttl
   │                (facts are fetched from Wikidata once, then read locally)
   ▼
factchecker/rules.py   rules R1-R8 -> verdict + explanation + evidence
   │
   ▼
app.py (Streamlit web app)  /  python -m factchecker (command line)
```

Example: *"Albert Einstein was born in Germany in 1879 and died in 1965."*

| Triple | Verdict | Why |
|---|---|---|
| (Albert Einstein, birthPlace, Germany) | SUPPORTED (R3) | Wikidata: born in Ulm; Ulm is located in Germany |
| (Albert Einstein, birthDate, 1879) | SUPPORTED (R1, R8) | matches 1879-03-14 at year precision |
| (Albert Einstein, deathDate, 1965) | CONTRADICTED (R2) | Wikidata: 1955-04-18, and a person has one death date |

## Knowledge representation

`kb/ontology.ttl` (OWL, Turtle) declares the classes (`fc:Person`, `fc:Place`,
`fc:Country`, `fc:City`, `fc:Occupation`, `fc:Claim`) and the relations the
system can check, each mapped to a Wikidata property:

| Relation | Wikidata | Closed world? | Extra axiom |
|---|---|---|---|
| `fc:birthDate`, `fc:deathDate` | P569, P570 | yes | functional |
| `fc:birthPlace`, `fc:deathPlace` | P19, P20 | yes | chain `(birthPlace locatedIn)` |
| `fc:citizenship` | P27 | no | |
| `fc:occupation` | P106 | no | chain `(occupation broaderClass)` |
| `fc:spouse` | P26 | no | symmetric |
| `fc:capital` | P36 | yes | sub-property of inverse of `locatedIn` |
| `fc:locatedIn` | P131, P17 | yes | transitive |

**The ontology drives the reasoning:** `factchecker/kb.py` reads these axioms
at start-up, so adding `fc:closedWorld true` or a property chain to a relation
changes how its claims are judged, without changing Python code.

`kb/facts.ttl` grows as the system is used: Wikidata facts it downloaded, plus
facts it derived (e.g. `wd:Q3012 fc:locatedIn wd:Q183`, Ulm is in Germany).
`kb/claims.ttl` stores every checked claim as RDF with its verdict and rules.

## Rules

| Rule | What it does |
|---|---|
| R1 | Exact match with a stored value -> SUPPORTED |
| R2 | Closed-world relation and a different value -> CONTRADICTED |
| R3 | Match through a property chain over a transitive relation (located in, subclass of) |
| R4 | Within a paragraph, death before birth or a lifespan over 122 years -> CONTRADICTED |
| R5 | A dated event (marriage, citizenship) before birth or after death -> CONTRADICTED |
| R6 | A capital must lie inside its country -> otherwise CONTRADICTED |
| R7 | Open world: no evidence is not counter-evidence -> UNVERIFIABLE |
| R8 | Dates are compared at the coarser precision ("1879" and "the 1870s" match 1879-03-14; "March 14" compares month and day) |
| R9 | Negation: "X was not born in Y" flips SUPPORTED and CONTRADICTED; UNVERIFIABLE stays |

## Set up (Windows, Python 3.11+)

```powershell
git clone https://github.com/waniyaa-11/llm-fact-checker.git
cd llm-fact-checker
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

If `activate` is blocked, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

## Run

| What | Command |
|---|---|
| Web app | `streamlit run app.py` |
| Command line | `python -m factchecker "Paris is the capital of France."` |
| Offline unit tests | `python -m pytest` |
| Test suite against live Wikidata (writes `results/test_results.csv`) | `python run_test_cases.py` |
| Preload ~200 countries and capitals into the KB | `python build_kb.py` |
| Query the local KB | `python -m factchecker --query queries/q6_local_contradicted_claims.rq` |
| Query with the OWL 2 RL reasoner | `python -m factchecker --query queries/q7_local_inferred_birthplaces.rq --reason` |
| KRR demonstration: facts, 7 queries, one example per rule (writes `results/krr_demo.md`) | `python demo_krr.py` |
| FEVER evaluation (see `data/README.md`; writes `results/fever_report.txt`) | `python evaluate.py data/shared_task_dev.jsonl --limit 300` |
| Report: LaTeX source, compile in Overleaf (see `overleaf/README.md`) | `overleaf/report/main.tex` |
| Retake the app screenshots (needs `pip install -r report/requirements.txt` and Microsoft Edge) | `python report/capture_screenshots.py` |

Queries `q1`-`q5` in `queries/` run on Wikidata: paste them into
https://query.wikidata.org. Queries `q6`-`q7` run on our local knowledge base.

Wikidata answers are cached in `.cache/wikidata.json`, so a repeated demo works
without internet. Wikimedia asks clients to identify themselves: set
`FACTCHECKER_USER_AGENT` to something like `llm-fact-checker/0.1 (your email)`.

## Project structure

```
app.py                      Streamlit web app
build_kb.py                 preload countries and capitals
evaluate.py                 FEVER accuracy, per-label P/R/F1, confusion matrix
run_test_cases.py           hand-written test suite -> results/test_results.csv
demo_krr.py                 KRR demonstration -> results/krr_demo.md
factchecker/
  extractor.py              text -> claims (sentence patterns, negation, dates)
  linker.py                 names -> Wikidata items
  wikidata.py               SPARQL endpoint + search API, with cache
  kb.py                     RDF knowledge base, reads the ontology
  rules.py                  rules R1-R9
  dates.py                  dates with precision
  pipeline.py               runs the steps in order
kb/ontology.ttl             classes, relations, axioms
kb/facts.ttl                downloaded + derived facts (grows)
queries/                    SPARQL queries for the KRR demonstration
tests/                      pytest tests + test_cases.csv
data/                       FEVER download instructions
results/                    test, FEVER and KRR-demo outputs (evidence for the report)
overleaf/report/            the project report in LaTeX (open in Overleaf)
report/                     app screenshot tool and screenshots
```

## Suggested split of work

- **Claim extraction + entity linking:** more sentence patterns in
  `extractor.py`, or an LLM that returns the same triples as JSON; better
  disambiguation in `linker.py`.
- **Knowledge base + rules:** more relations in the ontology, more rules,
  preload people in `build_kb.py`.
- **App + evaluation:** polish `app.py`, run `evaluate.py` on FEVER, extend
  `tests/test_cases.csv`, collect screenshots and numbers for the report.

Every member must understand the whole system: the instructor will ask.

## Known limitations

- Pattern-based extraction only handles simple sentences; complex or
  multi-subject sentences produce no claims (they become UNVERIFIABLE on FEVER).
- Pronouns are resolved to the last person mentioned.
- Wikidata can be incomplete or wrong, and FEVER was labelled against Wikipedia,
  not Wikidata, so some disagreements are expected.
- Historical borders: Wikidata places Ulm in today's Germany, not the 1879
  Kingdom of Wurttemberg.

## Acknowledgements and AI use

- Data: [Wikidata](https://www.wikidata.org) (CC0) and
  [FEVER](https://fever.ai) (Thorne et al., NAACL 2018; CC BY-SA 3.0).
- Libraries: rdflib, owlrl, requests, Streamlit, pytest.
- The initial starter code was generated with an AI assistant (Claude, by
  Anthropic). Section 5 of the project brief requires acknowledging this; each
  team member must read, test and be able to explain the code, and later
  AI-assisted changes should be noted here too.
