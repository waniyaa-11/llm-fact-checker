"""Offline tests for the ontology and the rules, using a small fake knowledge base.

The fake facts below mirror Wikidata, so every rule can be tested without
internet. run_test_cases.py runs similar cases against the real Wikidata.
"""
from pathlib import Path

import pytest

from factchecker.dates import PartialDate
from factchecker.extractor import extract_claims
from factchecker.kb import FC, KnowledgeBase, Value
from factchecker.linker import Entity
from factchecker.pipeline import CheckResult
from factchecker.rules import CONTRADICTED, SUPPORTED, UNVERIFIABLE, apply_temporal_rules, check_claim

ROOT = Path(__file__).resolve().parent.parent

ENTITIES = {  # name in text -> (qid, label, kind)
    "Albert Einstein": ("Q937", "Albert Einstein", "person"),
    "Mileva Maric": ("Q76346", "Mileva Marić", "person"),
    "Ulm": ("Q3012", "Ulm", "place"),
    "Germany": ("Q183", "Germany", "place"),
    "Princeton": ("Q138518", "Princeton", "place"),
    "France": ("Q142", "France", "place"),
    "Paris": ("Q90", "Paris", "place"),
    "Berlin": ("Q64", "Berlin", "place"),
    "Australia": ("Q408", "Australia", "place"),
    "Sydney": ("Q3130", "Sydney", "place"),
    "Canberra": ("Q3114", "Canberra", "place"),
    "physicist": ("Q169470", "physicist", "item"),
    "scientist": ("Q901", "scientist", "item"),
    "chemist": ("Q593644", "chemist", "item"),
}


def item(name):
    qid, label, _ = ENTITIES[name]
    return Value(qid, label)


def date(*parts):
    d = PartialDate(*parts)
    return Value(None, str(d), d)


STORED = {  # (qid, Wikidata property) -> values
    ("Q937", "P569"): [date(1879, 3, 14)],
    ("Q937", "P570"): [date(1955, 4, 18)],
    ("Q937", "P19"): [item("Ulm")],
    ("Q937", "P20"): [item("Princeton")],
    ("Q937", "P106"): [item("physicist")],
    ("Q937", "P26"): [item("Mileva Maric")],
    ("Q142", "P36"): [item("Paris")],
    ("Q408", "P36"): [item("Canberra")],
    ("Q3012", "P17"): [item("Germany")],
}
EDGES = {  # direct located-in / subclass-of links
    ("Q3012", "Q183"), ("Q64", "Q183"), ("Q90", "Q142"), ("Q3130", "Q408"),
    ("Q3114", "Q408"), ("Q169470", "Q901"),
}


class FakeFacts:
    def candidates(self, text, kind):
        e = ENTITIES.get(text)
        return [Entity(e[0], e[1])] if e and e[2] == kind else []

    def values(self, qid, rel):
        return [v for pid in rel.pids for v in STORED.get((qid, pid), [])]

    def reach(self, sources, targets, pids, via):
        for s in sources:
            seen, todo = {s}, [s]
            while todo:
                node = todo.pop()
                todo += [b for a, b in EDGES if a == node and b not in seen]
                seen.update(b for a, b in EDGES if a == node)
            for t in targets:
                if t in seen:
                    return s, t
        return None

    def lifespan(self, qid):
        b, d = STORED.get((qid, "P569")), STORED.get((qid, "P570"))
        return (b[0].date if b else None), (d[0].date if d else None)


@pytest.fixture(scope="module")
def relations():
    return KnowledgeBase(client=None, kb_dir=ROOT / "kb").relations


def check(text, relations):
    facts, results = FakeFacts(), []
    for claim in extract_claims(text):
        rel = relations[claim.relation]
        found = facts.candidates(claim.subject, rel.subject_kind)
        subject = found[0] if found else None
        results.append(CheckResult(claim, rel, subject, check_claim(claim, subject, rel, facts)))
    apply_temporal_rules(results, facts)
    return [(r.verdict.label, r.verdict.rules) for r in results]


# ------------------------------------------------------------ ontology
def test_ontology_drives_the_rules(relations):
    assert relations["birthDate"].pids == ("P569",)
    assert relations["birthDate"].closed_world is True
    assert relations["occupation"].closed_world is False
    assert relations["birthPlace"].chain_via == FC.locatedIn
    assert relations["birthPlace"].chain_pids == ("P131", "P17")
    assert relations["occupation"].chain_pids == ("P279",)
    assert relations["capital"].inverse_via == FC.locatedIn
    assert relations["locatedIn"].pids == ("P131", "P17")


# --------------------------------------------------------------- rules
def test_r1_exact_match(relations):
    assert check("Albert Einstein was born in Ulm.", relations) == [(SUPPORTED, ["R1"])]


def test_r2_closed_world_mismatch(relations):
    assert check("Albert Einstein died in 1965.", relations) == [(CONTRADICTED, ["R2"])]


def test_r3_place_chain(relations):
    assert check("Albert Einstein was born in Germany.", relations) == [(SUPPORTED, ["R3"])]


def test_r3_occupation_chain(relations):
    assert check("Albert Einstein was a scientist.", relations) == [(SUPPORTED, ["R3"])]


def test_r4_paragraph_contradicts_itself(relations):
    assert check("Zorblax Quintavius was born in 1950 and died in 1940.", relations) == [
        (CONTRADICTED, ["R7", "R4"]), (CONTRADICTED, ["R7", "R4"])]


def test_r5_event_after_death(relations):
    assert check("Albert Einstein married Mileva Maric in 1960.", relations) == [(CONTRADICTED, ["R1", "R5"])]


def test_r5_event_inside_lifespan_is_fine(relations):
    assert check("Albert Einstein married Mileva Maric in 1903.", relations) == [(SUPPORTED, ["R1"])]


def test_r6_capital_outside_country(relations):
    assert check("Berlin is the capital of France.", relations) == [(CONTRADICTED, ["R6", "R2"])]


def test_r2_capital_inside_country_but_wrong(relations):
    assert check("Sydney is the capital of Australia.", relations) == [(CONTRADICTED, ["R2"])]


def test_r7_unknown_person(relations):
    assert check("Zorblax Quintavius was born in 1950.", relations) == [(UNVERIFIABLE, ["R7"])]


def test_r7_open_world_occupation(relations):
    assert check("Albert Einstein was a chemist.", relations) == [(UNVERIFIABLE, ["R7"])]


def test_r8_year_matches_full_date(relations):
    assert check("Albert Einstein was born in 1879.", relations) == [(SUPPORTED, ["R1", "R8"])]


def test_wrong_day_is_contradicted(relations):
    assert check("Albert Einstein was born on 15 March 1879.", relations) == [(CONTRADICTED, ["R2"])]


def test_r9_negation_flips_supported(relations):
    assert check("Albert Einstein was not born in Ulm.", relations) == [(CONTRADICTED, ["R1", "R9"])]


def test_r9_negation_flips_contradicted(relations):
    assert check("Albert Einstein did not die in 1965.", relations) == [(SUPPORTED, ["R2", "R9"])]


def test_r9_negation_keeps_unverifiable(relations):
    assert check("Albert Einstein was never married to Marie Curie.", relations) == [(UNVERIFIABLE, ["R7"])]


def test_r8_decade_and_month_day(relations):
    assert check("Albert Einstein was born in the 1870s.", relations) == [(SUPPORTED, ["R1", "R8"])]
    assert check("Albert Einstein was born on March 14.", relations) == [(SUPPORTED, ["R1", "R8"])]
    assert check("Albert Einstein was born in July.", relations) == [(CONTRADICTED, ["R2"])]


def test_most_precise_stored_date_wins(relations):
    STORED[("Q937", "P570")] = [date(1955), date(1955, 4, 18)]
    try:
        assert check("Albert Einstein died on July 17, 1955.", relations) == [(CONTRADICTED, ["R2"])]
        assert check("Albert Einstein died in 1955.", relations) == [(SUPPORTED, ["R1", "R8"])]
    finally:
        STORED[("Q937", "P570")] = [date(1955, 4, 18)]


def test_any_death_date(relations):
    assert check("Albert Einstein died.", relations) == [(SUPPORTED, ["R1"])]
