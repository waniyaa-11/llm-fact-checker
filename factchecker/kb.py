"""The knowledge base: our ontology plus facts downloaded from Wikidata, in RDF.

Three RDF graphs, all saved as Turtle files in kb/:
  ontology.ttl  - hand-written classes, relations and axioms (read-only)
  facts.ttl     - Wikidata facts we downloaded, plus facts we derived
                  (e.g. "Ulm fc:locatedIn Germany"); it grows as you use the app
  claims.ttl    - every claim the system checked, with verdict and rules fired

The rules never call Wikidata directly; they ask this class, which answers
from facts.ttl when it can and fetches from Wikidata only when it must.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from rdflib import OWL, RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection

from .dates import PartialDate, from_rdf, parse_wikidata_date, to_rdf
from .linker import Entity
from .wikidata import WikidataClient, qid_of

# rdflib warns when a BC date such as "-0062-09-21"^^xsd:date has no Python date value;
# we only use the lexical form, so the warning is noise.
logging.getLogger("rdflib.term").setLevel(logging.ERROR)

FC = Namespace("http://example.org/factchecker#")
WD = Namespace("http://www.wikidata.org/entity/")
WDT = Namespace("http://www.wikidata.org/prop/direct/")

# Which kind of thing each ontology class is, for entity linking and checking
CLASS_KIND = {
    FC.Person: "person", FC.Place: "place", FC.Country: "place", FC.City: "place",
    FC.Occupation: "item", XSD.date: "date",
}


@dataclass(frozen=True)
class RelationInfo:
    """Everything the rules need to know about one ontology relation."""
    name: str                       # e.g. "birthPlace"
    label: str                      # e.g. "place of birth"
    domain: URIRef                  # class of the subject, e.g. fc:Person
    range: URIRef                   # class of the value, e.g. fc:Place
    pids: tuple[str, ...]           # Wikidata properties holding its values, e.g. ("P19",)
    closed_world: bool              # rule R2 applies
    chain_via: URIRef | None = None     # rule R3: transitive property in the chain axiom
    chain_pids: tuple[str, ...] = ()    # Wikidata properties that make up chain_via
    chain_label: str = ""
    inverse_via: URIRef | None = None   # rule R6: value must reach the subject through this
    inverse_pids: tuple[str, ...] = ()
    inverse_label: str = ""

    @property
    def subject_kind(self) -> str:
        return CLASS_KIND[self.domain]

    @property
    def value_kind(self) -> str:
        return CLASS_KIND[self.range]


@dataclass(frozen=True)
class Value:
    """One value Wikidata stores for (entity, relation): an item or a date."""
    qid: str | None
    label: str
    date: PartialDate | None = None

    def __str__(self) -> str:
        return str(self.date) if self.date else f"{self.label} ({self.qid})"


def _pid(uri) -> str | None:
    s = str(uri)
    return s[len(str(WDT)):] if s.startswith(str(WDT)) else None


class KnowledgeBase:
    def __init__(self, client: WikidataClient, kb_dir: str | Path = "kb"):
        self.client = client
        kb_dir = Path(kb_dir)
        self.ontology_path = kb_dir / "ontology.ttl"
        self.facts_path = kb_dir / "facts.ttl"
        self.claims_path = kb_dir / "claims.ttl"
        self.ontology = Graph().parse(self.ontology_path, format="turtle")
        self.facts = self._load(self.facts_path)
        self.claims = self._load(self.claims_path)
        self.relations = self._load_relations()

    @staticmethod
    def _load(path: Path) -> Graph:
        g = Graph()
        for prefix, ns in (("fc", FC), ("wd", WD), ("wdt", WDT)):
            g.bind(prefix, ns)
        if path.exists():
            g.parse(path, format="turtle")
        return g

    # ------------------------------------------------------------ ontology
    def _subproperty_pids(self, prop: URIRef) -> tuple[str, ...]:
        return tuple(sorted(p for s in self.ontology.subjects(RDFS.subPropertyOf, prop) if (p := _pid(s))))

    def _label(self, node) -> str:
        return str(self.ontology.value(node, RDFS.label) or node)

    def _load_relations(self) -> dict[str, RelationInfo]:
        """Read every checkable relation, and the axioms that drive the rules, from the ontology."""
        g = self.ontology
        props = set(g.subjects(RDF.type, OWL.ObjectProperty)) | set(g.subjects(RDF.type, OWL.DatatypeProperty))
        relations = {}
        for prop in props:
            if not str(prop).startswith(str(FC)):
                continue
            domain, rng = g.value(prop, RDFS.domain), g.value(prop, RDFS.range)
            if domain not in CLASS_KIND or rng not in CLASS_KIND:
                continue  # helper or bookkeeping property
            pids = tuple(p for o in g.objects(prop, OWL.equivalentProperty) if (p := _pid(o)))
            pids += self._subproperty_pids(prop)
            if not pids:
                continue
            closed = g.value(prop, FC.closedWorld)
            extra: dict = {}
            chain = g.value(prop, OWL.propertyChainAxiom)
            if chain is not None:
                steps = list(Collection(g, chain))
                if len(steps) == 2 and steps[0] == prop:
                    extra.update(chain_via=steps[1], chain_pids=self._subproperty_pids(steps[1]),
                                 chain_label=self._label(steps[1]))
            elif (prop, RDF.type, OWL.TransitiveProperty) in g:
                extra.update(chain_via=prop, chain_pids=pids, chain_label=self._label(prop))
            for parent in g.objects(prop, RDFS.subPropertyOf):
                inverse = g.value(parent, OWL.inverseOf)
                if inverse is not None:
                    extra.update(inverse_via=inverse, inverse_pids=self._subproperty_pids(inverse),
                                 inverse_label=self._label(inverse))
            name = str(prop)[len(str(FC)):]
            relations[name] = RelationInfo(
                name=name, label=self._label(prop), domain=domain, range=rng, pids=pids,
                closed_world=closed is not None and closed.toPython() is True, **extra)
        return relations

    # --------------------------------------------------------------- facts
    def values(self, qid: str, rel: RelationInfo) -> list[Value]:
        """Values Wikidata stores for (qid, rel); downloaded once, then read from facts.ttl."""
        out: list[Value] = []
        subject = WD[qid]
        for pid in rel.pids:
            if (subject, FC.fetched, WDT[pid]) not in self.facts:
                self._fetch(qid, pid, is_date=rel.value_kind == "date")
            for o in self.facts.objects(subject, WDT[pid]):
                if isinstance(o, Literal):
                    if d := from_rdf(str(o), str(o.datatype or "")):
                        out.append(Value(None, str(d), d))
                else:
                    label = self.facts.value(o, RDFS.label)
                    out.append(Value(qid_of(str(o)), str(label) if label else qid_of(str(o))))
        return list(dict.fromkeys(out))  # drop duplicates, keep order

    def _fetch(self, qid: str, pid: str, is_date: bool) -> None:
        subject = WD[qid]
        if is_date:
            rows = self.client.sparql(f"""
                SELECT ?time ?precision WHERE {{
                  wd:{qid} p:{pid} ?statement .
                  ?statement wikibase:rank ?rank .
                  FILTER(?rank != wikibase:DeprecatedRank)
                  ?statement psv:{pid} ?node .
                  ?node wikibase:timeValue ?time ; wikibase:timePrecision ?precision .
                }}""")
            for row in rows:
                if d := parse_wikidata_date(row["time"], int(row["precision"])):
                    lexical, dtype = to_rdf(d)
                    datatype = XSD[dtype] if dtype in ("date", "gYear", "gYearMonth") else FC[dtype]
                    self.facts.add((subject, WDT[pid], Literal(lexical, datatype=datatype, normalize=False)))
        else:
            rows = self.client.sparql(f"""
                SELECT ?value ?valueLabel WHERE {{
                  wd:{qid} wdt:{pid} ?value .
                  FILTER(STRSTARTS(STR(?value), "http://www.wikidata.org/entity/Q"))
                  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,mul". }}
                }}""")
            for row in rows:
                value = URIRef(row["value"])
                self.facts.add((subject, WDT[pid], value))
                if row.get("valueLabel"):
                    self.facts.set((value, RDFS.label, Literal(row["valueLabel"], lang="en")))
        self.facts.add((subject, FC.fetched, WDT[pid]))

    def reach(self, sources: list[str], targets: list[str], pids: tuple[str, ...],
              via: URIRef) -> tuple[str, str] | None:
        """First (s, t) such that s reaches t through `pids` any number of times.

        This computes the transitive closure that makes `via` (fc:locatedIn or
        fc:broaderClass) transitive. Positive answers are stored in facts.ttl
        as derived facts, e.g.  wd:Q3012 fc:locatedIn wd:Q183  (Ulm in Germany).
        """
        sources, targets = list(dict.fromkeys(sources)), list(dict.fromkeys(targets))
        if not sources or not targets or not pids:
            return None
        for s in sources:
            for t in targets:
                if s == t or (WD[s], via, WD[t]) in self.facts:
                    return s, t
        path = "|".join(f"wdt:{p}" for p in pids)
        target_values = " ".join(f"wd:{t}" for t in targets)
        # One query per source: with a fixed start node Wikidata walks the path
        # forwards. A VALUES list of start nodes can make it time out.
        for s in sources:
            rows = self.client.sparql(
                f"SELECT ?t WHERE {{ VALUES ?t {{ {target_values} }} wd:{s} ({path})* ?t . }} LIMIT 1")
            if rows:
                t = qid_of(rows[0]["t"])
                self.facts.add((WD[s], via, WD[t]))
                return s, t
        return None

    def lifespan(self, qid: str) -> tuple[PartialDate | None, PartialDate | None]:
        """(earliest recorded birth date, latest recorded death date)."""
        births = [v.date for v in self.values(qid, self.relations["birthDate"]) if v.date]
        deaths = [v.date for v in self.values(qid, self.relations["deathDate"]) if v.date]
        birth = min(births, key=lambda d: d.key()) if births else None
        death = max(deaths, key=lambda d: d.key()) if deaths else None
        return birth, death

    def note_entity(self, entity: Entity, cls: URIRef) -> None:
        """Remember a linked entity's class and label (e.g. wd:Q937 a fc:Person)."""
        node = WD[entity.qid]
        self.facts.add((node, RDF.type, cls))
        self.facts.set((node, RDFS.label, Literal(entity.label, lang="en")))

    # -------------------------------------------------------------- claims
    def record_claim(self, claim, subject: Entity | None, verdict) -> URIRef:
        """Store a checked claim as RDF (a reified triple with its verdict and rules)."""
        digest = hashlib.sha1(f"{claim.sentence}|{claim.relation}|{claim.value}".encode()).hexdigest()[:12]
        node = FC[f"claim_{digest}"]
        self.claims.remove((node, None, None))
        add = self.claims.add
        add((node, RDF.type, FC.Claim))
        add((node, FC.subjectText, Literal(claim.subject)))
        add((node, FC.relation, FC[claim.relation]))
        add((node, FC.claimedValue, Literal(claim.value)))
        add((node, FC.sourceSentence, Literal(claim.sentence)))
        add((node, FC.verdict, FC[verdict.label.capitalize()]))
        add((node, FC.explanation, Literal(verdict.explanation)))
        if claim.negated:
            add((node, FC.negated, Literal(True)))
        for rule in verdict.rules:
            add((node, FC.firedRule, Literal(rule)))
        if subject is not None:
            add((node, FC.about, WD[subject.qid]))
        return node

    # ---------------------------------------------------------- utilities
    def save(self) -> None:
        self.facts_path.parent.mkdir(parents=True, exist_ok=True)
        self.facts.serialize(destination=self.facts_path, format="turtle")
        self.claims.serialize(destination=self.claims_path, format="turtle")

    def stats(self) -> dict[str, int]:
        wikidata_facts = sum(1 for _, p, _ in self.facts if str(p).startswith(str(WDT)))
        derived = (len(list(self.facts.triples((None, FC.locatedIn, None))))
                   + len(list(self.facts.triples((None, FC.broaderClass, None)))))
        return {
            "ontology triples": len(self.ontology),
            "relations": len(self.relations),
            "Wikidata facts": wikidata_facts,
            "derived facts": derived,
            "entities": len(set(self.facts.subjects(RDFS.label, None))),
            "checked claims": len(set(self.claims.subjects(RDF.type, FC.Claim))),
        }

    def query(self, sparql: str, reason: bool = False):
        """Run SPARQL over ontology + facts + claims.

        With reason=True an OWL 2 RL reasoner (owlrl) first adds every fact the
        ontology entails, e.g. fc:birthPlace triples from wdt:P19 and, through
        the property chain, "Einstein fc:birthPlace Germany".
        """
        g = Graph()
        for prefix, ns in (("fc", FC), ("wd", WD), ("wdt", WDT)):
            g.bind(prefix, ns)
        g += self.ontology
        g += self.facts
        g += self.claims
        if reason:
            import owlrl
            owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
        ns = {"fc": FC, "wd": WD, "wdt": WDT, "rdf": RDF, "rdfs": RDFS, "owl": OWL, "xsd": XSD}
        return g.query(sparql, initNs=ns)
