"""Turn a paragraph into (subject, relation, value) claims.

This starter version uses hand-written sentence patterns, so it is free,
fast and predictable, but it only understands simple sentences such as:

    Albert Einstein was born in Ulm in 1879.
    He died in Princeton on 18 April 1955.
    He was a German-born theoretical physicist.
    He married Mileva Maric in 1903.
    He became a citizen of Switzerland in 1901.
    Paris is the capital of France.
    Ulm is a city in Germany.

TODO (extraction owner): add more patterns, or ask an LLM to return the same
Claim triples as JSON, restricted to the relations in kb/ontology.ttl.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .dates import DATE_PATTERN, MONTH_RE, PartialDate, parse_text_date

# A proper name: capitalised words, optionally joined by of/de/van/von/...
_UPPER = "A-ZÀ-ÖØ-Þ"
_WORD = rf"[{_UPPER}][\w'’\-]*(?:\.[{_UPPER}]\.?)?"
NAME = rf"{_WORD}(?:\s+(?:(?:of|de|da|del|der|van|von|la|le|al|bin)\s+)?{_WORD})*"

PRONOUNS = {"He", "She", "They", "His", "Her", "Their"}
NOT_A_SUBJECT = PRONOUNS | {
    "In", "On", "At", "The", "A", "An", "After", "Before", "During", "Later",
    "Today", "It", "Its", "This", "That", "There", "When", "While", "As",
} | {m for m in MONTH_RE.split("|")}

# Words that follow "was a" but are not occupations
NOT_OCCUPATIONS = {"person", "man", "woman", "boy", "girl", "child", "city", "town",
                   "village", "country", "capital", "member", "part", "lot", "great"}


@dataclass
class Claim:
    subject: str                         # as written, e.g. "Einstein"
    relation: str                        # ontology property name, e.g. "birthPlace"
    value: str                           # as written, e.g. "Ulm" or "14 March 1879"
    sentence: str                        # the sentence the claim came from
    date: PartialDate | None = None      # parsed value, for date relations
    event_date: PartialDate | None = None  # e.g. the "in 1903" of "married X in 1903"

    def __str__(self) -> str:
        when = f" (in {self.event_date})" if self.event_date else ""
        return f"({self.subject}, {self.relation}, {self.value}){when}"


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
# (?<![\w-]) stops "German-born" from counting as the trigger "born"
_TRIGGERS = re.compile(r"(?<![\w\-])(born|died|passed away|married|wife|husband|citizen of|was an?|is an?)\b")
_PLACE = re.compile(rf"\b(?:in|at)\s+(?!(?:{MONTH_RE})\b)({NAME})")
_DATE = re.compile(DATE_PATTERN)

_CAPITAL_1 = re.compile(rf"({NAME})\s+(?:is|was|has been)\s+the\s+capital(?:\s+city)?\s+of\s+({NAME})")
_CAPITAL_2 = re.compile(rf"\b[Tt]he\s+capital(?:\s+city)?\s+of\s+({NAME})\s+(?:is|was)\s+({NAME})")
_LOCATED = re.compile(
    rf"({NAME})\s+(?:is|was)\s+(?:an?\s+(?:\w+\s+)?(?:city|town|village|municipality|region|state|province|country)\s+)?"
    rf"(?:located\s+|situated\s+)?in\s+({NAME})"
)
_SPOUSE = re.compile(rf"^(?:married(?:\s+to)?|wife|husband)\s*,?\s+(?:was\s+|is\s+)?({NAME})")
_OCCUPATION = re.compile(
    r"^(?:was|is)\s+an?\s+(?:[A-Z][\w\-]*\s+)*"           # skip capitalised adjectives ("German-born")
    r"((?:(?!and\b|who\b|in\b|from\b|at\b|of\b|with\b|known\b|for\b|by\b)[a-z][a-z\-]*\s*){1,3})"
)


def split_sentences(text: str) -> list[str]:
    text = " ".join(text.split())
    return [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]


def _clean(sentence: str) -> str:
    return sentence.rstrip(" .!?;:")


def _first_subject(sentence: str) -> str | None:
    for m in re.finditer(NAME, sentence):
        name = m.group(0)
        # drop a leading non-name word such as "In" in "In 1879 Einstein ..."
        if name.split()[0] in NOT_A_SUBJECT:
            continue
        return name
    return None


def _place_claims(sentence: str) -> list[Claim]:
    s = _clean(sentence)
    claims = []
    if m := _CAPITAL_1.search(s):
        claims.append(Claim(m[2], "capital", m[1], sentence))
    elif m := _CAPITAL_2.search(s):
        claims.append(Claim(m[1], "capital", m[2], sentence))
    elif (m := _LOCATED.search(s)) and m[1] not in NOT_A_SUBJECT:
        claims.append(Claim(m[1], "locatedIn", m[2], sentence))
    return claims


def _segments(sentence: str) -> list[tuple[str, str]]:
    """Split a sentence at trigger words: [('born', 'born in Ulm in 1879 and'), ...]."""
    hits = list(_TRIGGERS.finditer(sentence))
    out = []
    for i, m in enumerate(hits):
        end = hits[i + 1].start() if i + 1 < len(hits) else len(sentence)
        out.append((m.group(1).lower(), sentence[m.start():end]))
    return out


def _person_claims(subject: str, sentence: str) -> list[Claim]:
    s = _clean(sentence)
    claims: list[Claim] = []
    for trigger, seg in _segments(s):
        date_m = _DATE.search(seg)
        date = parse_text_date(date_m.group(0)) if date_m else None
        if trigger in ("born", "died", "passed away"):
            kind = "birth" if trigger == "born" else "death"
            if date:
                claims.append(Claim(subject, f"{kind}Date", date_m.group(0), sentence, date=date))
            if place := _PLACE.search(seg):
                claims.append(Claim(subject, f"{kind}Place", place.group(1), sentence))
        elif trigger in ("married", "wife", "husband"):
            if m := _SPOUSE.search(seg):
                claims.append(Claim(subject, "spouse", m.group(1), sentence, event_date=date))
        elif trigger == "citizen of":
            if m := re.match(rf"citizen of\s+({NAME})", seg):
                claims.append(Claim(subject, "citizenship", m.group(1), sentence, event_date=date))
        elif trigger in ("was a", "was an", "is a", "is an"):
            if m := _OCCUPATION.search(seg):
                words = m.group(1).split()
                if words and words[-1] not in NOT_OCCUPATIONS:
                    claims.append(Claim(subject, "occupation", " ".join(words), sentence))
    return claims


def extract_claims(text: str) -> list[Claim]:
    """All claims in a paragraph, in reading order. 'He'/'She' refer to the last person."""
    claims: list[Claim] = []
    last_person: str | None = None
    for sentence in split_sentences(text):
        place = _place_claims(sentence)
        if place:
            claims.extend(place)
            continue
        first_word = sentence.split()[0] if sentence.split() else ""
        if first_word in PRONOUNS:
            subject = last_person
        else:
            subject = _first_subject(sentence)
        if not subject:
            continue
        found = _person_claims(subject, sentence)
        if found:
            claims.extend(found)
            last_person = subject
    return claims
