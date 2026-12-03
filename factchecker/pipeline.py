"""The whole pipeline: text -> claims -> entities -> knowledge base -> rules -> verdicts."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .extractor import Claim, extract_claims
from .kb import KnowledgeBase, RelationInfo, Value
from .linker import Entity, EntityLinker
from .rules import UNVERIFIABLE, Verdict, apply_temporal_rules, check_claim
from .wikidata import WikidataClient, WikidataUnavailable

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class CheckResult:
    claim: Claim
    relation: RelationInfo
    subject: Entity | None
    verdict: Verdict


class _Facts:
    """Adapter giving the rules one object for linking and for the knowledge base."""

    def __init__(self, kb: KnowledgeBase, linker: EntityLinker):
        self.kb, self.linker = kb, linker

    def candidates(self, text: str, kind: str) -> list[Entity]:
        return self.linker.candidates(text, kind)

    def values(self, qid: str, rel: RelationInfo) -> list[Value]:
        return self.kb.values(qid, rel)

    def reach(self, sources, targets, pids, via):
        return self.kb.reach(sources, targets, pids, via)

    def lifespan(self, qid: str):
        return self.kb.lifespan(qid)


class FactChecker:
    def __init__(self, root: str | Path = ROOT, offline: bool = False):
        root = Path(root)
        self.client = WikidataClient(root / ".cache" / "wikidata.json", offline=offline)
        self.kb = KnowledgeBase(self.client, root / "kb")
        self.linker = EntityLinker(self.client)
        self.facts = _Facts(self.kb, self.linker)

    def check(self, text: str, save: bool = True) -> list[CheckResult]:
        results: list[CheckResult] = []
        for claim in extract_claims(text):
            rel = self.kb.relations.get(claim.relation)
            if rel is None:
                continue  # the extractor found a relation the ontology does not define
            subject = None
            try:
                subject = self.linker.link(claim.subject, rel.subject_kind)
                if subject:
                    self.kb.note_entity(subject, rel.domain)
                verdict = check_claim(claim, subject, rel, self.facts)
                if verdict.interpreted_as:
                    self.kb.note_entity(verdict.interpreted_as, rel.range)
            except WikidataUnavailable as e:
                verdict = Verdict(UNVERIFIABLE, ["R7"], f"Wikidata could not be reached ({e}).")
            results.append(CheckResult(claim, rel, subject, verdict))
        try:
            apply_temporal_rules(results, self.facts)
        except WikidataUnavailable:
            pass  # R5 needs lifespans from Wikidata; skip it when offline
        for r in results:
            self.kb.record_claim(r.claim, r.subject, r.verdict)
        if save:
            self.kb.save()
        return results
