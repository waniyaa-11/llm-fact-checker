"""Entity linking: map a name in the text to Wikidata items ("Einstein" -> Q937).

Names are ambiguous ("Paris" is a city, a person, a film...). We use the
ontology's expected type to filter the search results:
    person -> must be an instance of human (wdt:P31 wd:Q5)
    place  -> must have coordinates (wdt:P625), a cheap test for "is a place"
    item   -> no filter (used for occupations)
"""
from __future__ import annotations

from dataclasses import dataclass

from .wikidata import WikidataClient, qid_of

TYPE_TESTS = {
    "person": "?item wdt:P31 wd:Q5 .",
    "place": "?item wdt:P625 ?coordinates .",
}


@dataclass(frozen=True)
class Entity:
    qid: str
    label: str
    description: str = ""

    @property
    def url(self) -> str:
        return f"https://www.wikidata.org/wiki/{self.qid}"

    def __str__(self) -> str:
        return f"{self.label} ({self.qid})"


class EntityLinker:
    def __init__(self, client: WikidataClient):
        self.client = client
        self._memo: dict[tuple[str, str], list[Entity]] = {}

    def candidates(self, text: str, kind: str, limit: int = 3) -> list[Entity]:
        """Up to `limit` items of the right type, best first; exact name matches go first."""
        key = (text.lower(), kind)
        if key in self._memo:
            return self._memo[key][:limit]
        found = self._search(text, kind)
        if not found and text.startswith("The "):
            found = self._search(text[4:], kind)   # "The University of X" -> "University of X"
        self._memo[key] = found
        return found[:limit]

    def _search(self, text: str, kind: str) -> list[Entity]:
        results = self.client.search(text)
        ids = [r["id"] for r in results]
        if kind in TYPE_TESTS and ids:
            values = " ".join(f"wd:{i}" for i in ids)
            rows = self.client.sparql(
                f"SELECT DISTINCT ?item WHERE {{ VALUES ?item {{ {values} }} {TYPE_TESTS[kind]} }}")
            allowed = {qid_of(r["item"]) for r in rows}
            results = [r for r in results if r["id"] in allowed]

        def exact(r: dict) -> bool:
            names = {r.get("label", "").lower(), r.get("match", {}).get("text", "").lower()}
            return text.lower() in names

        results.sort(key=lambda r: not exact(r))  # stable: keeps Wikidata's ranking otherwise
        return [Entity(r["id"], r.get("label", r["id"]), r.get("description", "")) for r in results]

    def link(self, text: str, kind: str) -> Entity | None:
        found = self.candidates(text, kind, limit=1)
        return found[0] if found else None
