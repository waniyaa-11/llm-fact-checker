"""Preload the knowledge base so it holds more than a few demo facts.

    python build_kb.py

Downloads every current sovereign state with its capital and the capital's
country (about 200 countries, 1000+ triples) into kb/facts.ttl.

TODO (knowledge-base owner): also preload a few hundred well-known people
(birth/death dates and places), e.g. all Nobel laureates in physics.
"""
from rdflib import RDF, RDFS, Literal, URIRef

from factchecker import FactChecker
from factchecker.kb import FC, WDT

CAPITALS = """
SELECT ?country ?countryLabel ?capital ?capitalLabel ?capitalCountry WHERE {
  ?country wdt:P31 wd:Q3624078 ;          # instance of: sovereign state
           wdt:P36 ?capital .             # capital
  FILTER NOT EXISTS { ?country wdt:P576 ?dissolved }
  OPTIONAL { ?capital wdt:P17 ?capitalCountry . }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}"""


def main() -> None:
    checker = FactChecker()
    kb = checker.kb
    rows = checker.client.sparql(CAPITALS)
    for row in rows:
        country, capital = URIRef(row["country"]), URIRef(row["capital"])
        kb.facts.add((country, RDF.type, FC.Country))
        kb.facts.set((country, RDFS.label, Literal(row["countryLabel"], lang="en")))
        kb.facts.add((country, WDT.P36, capital))
        kb.facts.add((country, FC.fetched, WDT.P36))
        kb.facts.add((capital, RDF.type, FC.City))
        kb.facts.set((capital, RDFS.label, Literal(row["capitalLabel"], lang="en")))
        if row.get("capitalCountry"):
            kb.facts.add((capital, WDT.P17, URIRef(row["capitalCountry"])))
            kb.facts.add((capital, FC.fetched, WDT.P17))
    kb.save()
    print(f"Loaded {len(rows)} country-capital rows.")
    for name, count in kb.stats().items():
        print(f"  {name}: {count}")


if __name__ == "__main__":
    main()
