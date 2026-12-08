"""The reasoning rules. Each verdict lists the rules that fired and explains why.

R1-R3 and R6-R8 check one claim against the knowledge base; their behaviour
comes from axioms in kb/ontology.ttl (closedWorld, property chains, inverse).
R4-R5 are temporal rules that look at all claims about the same person.
R9 flips the verdict of a negated claim ("was not born in ...").
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Protocol

from .dates import PRECISION_NAMES, PartialDate, compare_dates, is_before
from .extractor import Claim
from .kb import RelationInfo, Value
from .linker import Entity

SUPPORTED, CONTRADICTED, UNVERIFIABLE = "SUPPORTED", "CONTRADICTED", "UNVERIFIABLE"
MAX_LIFESPAN = 122  # longest verified human lifespan (Jeanne Calment)

RULES = {
    "R1": "Exact match: the claimed value is one Wikidata stores -> SUPPORTED.",
    "R2": "Closed-world mismatch: the relation is marked fc:closedWorld (e.g. a person has one "
          "birth date) and the claimed value differs from every stored value -> CONTRADICTED.",
    "R3": "Property chain: a value also matches through a transitive relation declared with "
          "owl:propertyChainAxiom, e.g. born in Ulm + Ulm located in Germany -> born in Germany; "
          "professor + professor subclass of researcher -> researcher.",
    "R4": "Lifespan order: within one paragraph a person's death cannot come before their "
          f"birth, and a lifespan cannot exceed {MAX_LIFESPAN} years -> CONTRADICTED.",
    "R5": "Events within a lifespan: a dated event (marriage, citizenship) cannot happen "
          "before the person's birth or after their death -> CONTRADICTED.",
    "R6": "Capital consistency: fc:capital is a sub-property of the inverse of fc:locatedIn, "
          "so a capital must lie inside its country -> otherwise CONTRADICTED.",
    "R7": "Open world: no evidence is not counter-evidence. Unknown entities, missing values and "
          "mismatches on open-world relations (occupation, spouse, citizenship) -> UNVERIFIABLE.",
    "R8": "Date precision: dates are compared at the coarser of the two precisions, so "
          "'1879' matches 1879-03-14 and 'the 1970s' matches 1978; 'February 5' compares month and day.",
    "R9": "Negation: 'X was not born in Y' is CONTRADICTED when 'X was born in Y' is SUPPORTED, "
          "and SUPPORTED when it is CONTRADICTED; UNVERIFIABLE stays UNVERIFIABLE.",
}


@dataclass
class Verdict:
    label: str                     # SUPPORTED / CONTRADICTED / UNVERIFIABLE
    rules: list[str]               # rules that fired, in order
    explanation: str
    evidence: list[str] = field(default_factory=list)
    interpreted_as: Entity | None = None   # which Wikidata item the claimed value was read as


class Facts(Protocol):
    """What the rules need from the knowledge base (tests pass in a fake one)."""
    def candidates(self, text: str, kind: str) -> list[Entity]: ...
    def values(self, qid: str, rel: RelationInfo) -> list[Value]: ...
    def reach(self, sources: list[str], targets: list[str], pids: tuple[str, ...], via) -> tuple[str, str] | None: ...
    def lifespan(self, qid: str) -> tuple[PartialDate | None, PartialDate | None]: ...


def _join(values) -> str:
    items = [str(v) for v in values]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


# ---------------------------------------------------------------- one claim
def check_claim(claim: Claim, subject: Entity | None, rel: RelationInfo, facts: Facts) -> Verdict:
    if subject is None:
        return Verdict(UNVERIFIABLE, ["R7"],
                       f"'{claim.subject}' was not found in Wikidata as a {rel.subject_kind}, "
                       "so there is no evidence either way.")
    if rel.value_kind == "date":
        verdict = _check_date(claim, subject, rel, facts)
    else:
        verdict = _check_item(claim, subject, rel, facts)
    return negate(verdict) if claim.negated else verdict


def negate(verdict: Verdict) -> Verdict:
    """Rule R9: the verdict of 'not P' from the verdict of P."""
    flipped = {SUPPORTED: CONTRADICTED, CONTRADICTED: SUPPORTED}.get(verdict.label)
    if flipped is None:
        verdict.explanation = f"The claim is negated, but the positive claim is unverifiable: {verdict.explanation}"
        return verdict
    verdict.label = flipped
    verdict.rules.append("R9")
    verdict.explanation = (f"The claim is negated ('not'), so it is {flipped} because the positive "
                           f"claim is {'SUPPORTED' if flipped == CONTRADICTED else 'CONTRADICTED'}: "
                           f"{verdict.explanation}")
    return verdict


def _check_date(claim: Claim, subject: Entity, rel: RelationInfo, facts: Facts) -> Verdict:
    stored = [v.date for v in facts.values(subject.qid, rel) if v.date]
    evidence = [f"Wikidata: {subject} - {rel.label} - {d}" for d in stored]
    if claim.any_value:  # "X died." only claims that some date exists
        if stored:
            return Verdict(SUPPORTED, ["R1"], f"Wikidata records a {rel.label} for {subject}: {_join(stored)}.",
                           evidence)
        return Verdict(UNVERIFIABLE, ["R7"],
                       f"Wikidata records no {rel.label} for {subject}; that does not prove the opposite.")
    if claim.date is None:
        return Verdict(UNVERIFIABLE, ["R7"], f"Could not read a date from '{claim.value}'.")
    if not stored:
        return Verdict(UNVERIFIABLE, ["R7"],
                       f"Wikidata has no {rel.label} for {subject}; missing evidence is not counter-evidence.")
    # Compare with the most precise values only: if Wikidata has both "1830" and 1830-12-17,
    # "July 17, 1830" must not match the year-only value.
    best = max(d.precision for d in stored)
    comparable = False
    for d in [d for d in stored if d.precision == best]:
        equal, precision = compare_dates(claim.date, d)
        comparable = comparable or equal is not None
        if equal:
            rules, note = ["R1"], ""
            if claim.date.year is None or precision < max(claim.date.precision, d.precision):
                rules.append("R8")
                note = f" (compared at {PRECISION_NAMES.get(precision, 'day')} precision)"
            return Verdict(SUPPORTED, rules,
                           f"The claimed {rel.label} {claim.date} matches Wikidata's {d}{note}.", evidence)
    if not comparable:
        return Verdict(UNVERIFIABLE, ["R8", "R7"],
                       f"Wikidata's {rel.label} ({_join(stored)}) is too imprecise to compare with {claim.date}.",
                       evidence)
    if rel.closed_world:
        return Verdict(CONTRADICTED, ["R2"],
                       f"A person has one {rel.label}; Wikidata records {_join(stored)}, not {claim.date}.",
                       evidence)
    return Verdict(UNVERIFIABLE, ["R7"],
                   f"{claim.date} is not among the stored values ({_join(stored)}), "
                   f"but {rel.label} is open-world.", evidence)


def _check_item(claim: Claim, subject: Entity, rel: RelationInfo, facts: Facts) -> Verdict:
    candidates = facts.candidates(claim.value, rel.value_kind)
    if not candidates:
        return Verdict(UNVERIFIABLE, ["R7"],
                       f"'{claim.value}' was not found in Wikidata as a {rel.value_kind}.")
    claimed = candidates[0]
    cand_ids = [c.qid for c in candidates]
    stored = facts.values(subject.qid, rel)
    stored_ids = [v.qid for v in stored if v.qid]
    names = {v.qid: v.label for v in stored} | {c.qid: c.label for c in candidates} | {subject.qid: subject.label}
    evidence = [f"Wikidata: {subject} - {rel.label} - {v}" for v in stored]

    # R6: the value must stand in the inverse relation to the subject
    if rel.inverse_via is not None:
        hit = facts.reach(cand_ids, [subject.qid], rel.inverse_pids, rel.inverse_via)
        if hit is None:
            also = f" Wikidata gives {_join(stored)} as the {rel.label}." if stored else ""
            return Verdict(CONTRADICTED, ["R6"] + (["R2"] if stored and rel.closed_world else []),
                           f"{claimed} is not {rel.inverse_label} {subject}, so it cannot be its {rel.label}.{also}",
                           evidence, claimed)
        evidence.append(f"Consistency (R6): {names[hit[0]]} is {rel.inverse_label} {subject.label}")

    if not stored:
        return Verdict(UNVERIFIABLE, ["R7"],
                       f"Wikidata has no {rel.label} for {subject}; missing evidence is not counter-evidence.",
                       evidence, claimed)

    # R1: exact match, trying each reading of an ambiguous name
    for c in candidates:
        if c.qid in stored_ids:
            return Verdict(SUPPORTED, ["R1"], f"Wikidata states that the {rel.label} of {subject} is {c}.",
                           evidence, c)

    # R3: match through the transitive relation of the property chain
    if rel.chain_via is not None:
        if hit := facts.reach(stored_ids, cand_ids, rel.chain_pids, rel.chain_via):
            s, t = names.get(hit[0], hit[0]), names.get(hit[1], hit[1])
            return Verdict(SUPPORTED, ["R3"],
                           f"Wikidata gives {s} as the {rel.label} of {subject.label}, and {s} is "
                           f"{rel.chain_label} {t} (transitively), so the claim follows.",
                           evidence + [f"Derived: {s} - {rel.chain_label} - {t}"],
                           next(c for c in candidates if c.qid == hit[1]))
        if hit := facts.reach(cand_ids, stored_ids, rel.chain_pids, rel.chain_via):
            s, t = names.get(hit[0], hit[0]), names.get(hit[1], hit[1])
            return Verdict(UNVERIFIABLE, ["R3", "R7"],
                           f"{s} is {rel.chain_label} {t}, which Wikidata gives as the {rel.label}; "
                           "the claim is consistent but more specific than the evidence.", evidence, claimed)

    if rel.closed_world:
        return Verdict(CONTRADICTED, ["R2"],
                       f"Wikidata gives {_join(stored)} as the {rel.label} of {subject.label}, not {claimed}.",
                       evidence, claimed)
    return Verdict(UNVERIFIABLE, ["R7"],
                   f"{claimed} is not among the {rel.label} values Wikidata lists for {subject.label} "
                   f"({_join(stored)}), but this relation is open-world, so it may just be missing.",
                   evidence, claimed)


# ------------------------------------------------------- temporal rules
def lifespan_problem(birth: PartialDate, death: PartialDate) -> str | None:
    if birth.year is None or death.year is None:
        return None
    if is_before(death, birth):
        return f"death ({death}) comes before birth ({birth})"
    if death.year - birth.year > MAX_LIFESPAN:
        return f"a lifespan of {death.year - birth.year} years is impossible (the record is {MAX_LIFESPAN})"
    return None


def _overrule(verdict: Verdict, rule: str, message: str, keep_supported: bool) -> None:
    if keep_supported and verdict.label == SUPPORTED:
        return
    verdict.label = CONTRADICTED
    verdict.rules.append(rule)
    verdict.explanation = f"{message} {verdict.explanation}".strip()


def apply_temporal_rules(results: list, facts: Facts) -> None:
    """R4 and R5, applied to all results about the same subject. Updates verdicts in place.

    `results` holds objects with .claim, .subject and .verdict (see pipeline.CheckResult).
    """
    groups: dict[str, list] = defaultdict(list)
    for r in results:
        groups[r.subject.qid if r.subject else f"text:{r.claim.subject}"].append(r)

    for group in groups.values():
        # only positive, dated claims assert a lifespan
        def dated(relation: str) -> list:
            return [r for r in group if r.claim.relation == relation and r.claim.date and not r.claim.negated]
        births, deaths = dated("birthDate"), dated("deathDate")

        # R4: the paragraph's own birth and death dates must be in order
        for b in births:
            for d in deaths:
                if problem := lifespan_problem(b.claim.date, d.claim.date):
                    for r in (b, d):  # a claim Wikidata supports stays SUPPORTED: the other one is wrong
                        _overrule(r.verdict, "R4", f"The paragraph contradicts itself: {problem}.",
                                  keep_supported=True)

        # R5: dated events must fall inside the lifespan (Wikidata's, else the paragraph's)
        events = [r for r in group if r.claim.event_date and not r.claim.negated]
        if not events:
            continue
        subject = events[0].subject
        birth, death = facts.lifespan(subject.qid) if subject else (None, None)
        birth = birth or (births[0].claim.date if births else None)
        death = death or (deaths[0].claim.date if deaths else None)
        for r in events:
            when, who = r.claim.event_date, r.claim.subject
            if birth and is_before(when, birth):
                _overrule(r.verdict, "R5", f"{when} is before {who} was born ({birth}).", keep_supported=False)
            elif death and is_before(death, when):
                _overrule(r.verdict, "R5", f"{when} is after {who} died ({death}).", keep_supported=False)
