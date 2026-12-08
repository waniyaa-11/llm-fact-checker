"""Turn a paragraph into (subject, relation, value) claims.

Hand-written sentence patterns: free, fast and predictable, but only for
simple sentences about people and places, such as:

    Albert Einstein was born in Ulm in 1879.          birthPlace, birthDate
    On August 19, 1945, Ian Gillan was born.          birthDate (date in front)
    1990 was the year Emma Watson was born.           birthDate
    Alexandra Daddario was not born on March 16, 1986.  negated birthDate
    He died in Princeton on 18 April 1955.            deathPlace, deathDate
    Amy Winehouse died.                               deathDate (any date)
    He was a German-born theoretical physicist.       occupation
    He married Mileva Maric in 1903.                  spouse (+ event date)
    He became a citizen of Switzerland in 1901.       citizenship (+ event date)
    Paris is the capital of France.                   capital
    Ulm is a city in Germany.                         locatedIn

A sentence whose grammatical subject is not a name at the start ("The
American actor that plays Chumlee was born ...", "Stomp the Yard stars an
actress born in ...") produces no claim: guessing would attach the fact to
the wrong entity.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .dates import MONTH_RE, PartialDate, find_date

# A proper name: capitalised words or initials ("Albert S. Ruddy"), optionally
# joined by of/the/de/van/... ("Sejong the Great", "Port of Spain").
_UPPER = "A-ZÀ-ÖØ-Þ"
_WORD = rf"(?:[{_UPPER}]\.(?:[{_UPPER}]\.)*|[{_UPPER}][\w'’\-]*)"
_JOIN = r"(?:of|the|de|da|del|der|du|di|van|von|la|le|al|bin|at|y)"
NAME = rf"{_WORD}(?:\s+(?:{_JOIN}\s+)?{_WORD})*"

PRONOUNS = {"He", "She", "They", "His", "Her", "Their"}
NOT_A_SUBJECT = PRONOUNS | {
    "In", "On", "At", "The", "A", "An", "After", "Before", "During", "Later",
    "Today", "It", "Its", "This", "That", "There", "When", "While", "As", "Some",
    "Many", "Most", "One", "Both", "Every", "No", "Someone", "Somebody",
} | set(MONTH_RE.split("|"))

# Words that follow "was a" but are not occupations
NOT_OCCUPATIONS = {
    "person", "man", "woman", "boy", "girl", "child", "people", "city", "town", "village",
    "country", "capital", "member", "part", "lot", "citizen", "native", "resident", "fan",
    "friend", "wife", "husband", "son", "daughter", "father", "mother", "brother", "sister",
    "film", "movie", "series", "show", "album", "song", "band", "book", "novel", "game",
    "company", "team", "character", "kind", "type", "example", "place", "thing", "one",
}

# Words allowed between the subject and the first trigger ("was not", "is American and was")
_GAP_WORDS = {
    "was", "is", "were", "are", "has", "have", "had", "been", "be", "being", "later", "also",
    "first", "then", "not", "never", "reportedly", "eventually", "finally", "once", "actually",
    "officially", "legally", "did", "does", "do", "didn", "doesn", "wasn", "isn", "t", "got",
    "became", "and", "both", "still", "originally", "allegedly",
}


@dataclass
class Claim:
    subject: str                           # as written, e.g. "Einstein"
    relation: str                          # ontology property name, e.g. "birthPlace"
    value: str                             # as written, e.g. "Ulm" or "14 March 1879"
    sentence: str                          # the sentence the claim came from
    date: PartialDate | None = None        # parsed value, for date relations
    event_date: PartialDate | None = None  # e.g. the "in 1903" of "married X in 1903"
    negated: bool = False                  # "was NOT born in ..." (rule R9)
    any_value: bool = False                # "X died." claims only that some value exists

    def __str__(self) -> str:
        when = f" (in {self.event_date})" if self.event_date else ""
        neg = "NOT " if self.negated else ""
        return f"{neg}({self.subject}, {self.relation}, {self.value}){when}"


_SENTENCE_END = re.compile(
    r"(?<!\b[A-Z]\.)(?<!\bDr\.)(?<!\bMr\.)(?<!\bSt\.)(?<!\bJr\.)(?<!\bMrs\.)(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
_TRIGGERS = re.compile(
    r"(?<![\w\-])(born|died|die|passed away|married|marry|wife|husband|citizen of|was an?|is an?)\b")
_NEG = re.compile(r"\b(?:not|never)\b|n['’]t\b")
_PLACE = re.compile(rf"\b(?:in|at)\s+(?!(?:{MONTH_RE})\b)({NAME})")
_PAREN = re.compile(r"\s*\([^)]*\)")
_APPOSITIVE = re.compile(r",\s+(?:who|whose|which|a|an|the|known|also)\b[^,]*,")
_LEAD_WORD = re.compile(r"^(?:In|On|During)\s+")
_LEAD_SPLIT = re.compile(rf"(?:,\s+|\s+)(?=[{_UPPER}][a-z])")
_INEXACT = re.compile(r"\b(?:before|after|until|since|by|around|about|approximately|circa|nearly)\s+(?:the\s+)?$")
_YEAR_WHEN = re.compile(r"^(\d{4})\s+(?:was|is)\s+the\s+year\s+(?:when\s+|that\s+|in\s+which\s+)?(?P<rest>.+)$")

_NOT = r"(?:(?P<neg>not|never)\s+)?"
_CAPITAL_1 = re.compile(   # Paris is the capital of France
    rf"^(?P<val>{NAME})\s+(?:is|was|has been)\s+{_NOT}the\s+capital(?:\s+city)?\s+of\s+(?P<subj>{NAME})")
_CAPITAL_2 = re.compile(   # The capital of France is Paris
    rf"^[Tt]he\s+capital(?:\s+city)?\s+of\s+(?P<subj>{NAME})\s+(?:is|was)\s+{_NOT}(?P<val>{NAME})")
_CAPITAL_3 = re.compile(   # France's capital is Paris
    rf"^(?P<subj>{NAME})['’]s\s+capital(?:\s+city)?\s+(?:is|was)\s+{_NOT}(?P<val>{NAME})")
_LOCATED = re.compile(     # Ulm is (a city) (located) in Germany
    rf"^(?P<subj>{NAME})\s+(?:is|was)\s+{_NOT}(?:an?\s+(?:\w+\s+)?(?:city|town|village|municipality|region|"
    rf"state|province|country|island|university|building)\s+)?(?:located\s+|situated\s+|based\s+)?in\s+"
    rf"(?P<val>{NAME})")
_SPOUSE = re.compile(rf"^(?:married|marry)(?:\s+to)?\s*,?\s+({NAME})|^(?:wife|husband)\s*,?\s+(?:was\s+|is\s+)?({NAME})")
_OCCUPATION = re.compile(
    r"^(?:was|is)\s+an?\s+(?:[A-Z][\w\-]*\s+)*"           # skip capitalised adjectives ("German-born")
    r"((?:(?!and\b|who\b|in\b|from\b|at\b|of\b|with\b|known\b|for\b|by\b|that\b)[a-z][a-z\-]*\s*){1,3})"
)


def split_sentences(text: str) -> list[str]:
    text = " ".join(text.split())
    return [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]


def _prepare(sentence: str) -> tuple[str, PartialDate | None]:
    """Strip end punctuation, brackets and appositives; pull a leading date out of the way."""
    s = sentence.strip().rstrip(" .!?;:")
    s = _PAREN.sub("", s)
    s = _APPOSITIVE.sub("", s)
    lead = None
    if m := _YEAR_WHEN.match(s):
        lead, s = PartialDate(int(m[1])), m["rest"]
    elif m := _LEAD_WORD.match(s):
        # "On 14 March 1879, Albert Einstein ...": the lead phrase must be exactly one date
        body = s[m.end():]
        for split in _LEAD_SPLIT.finditer(body):
            phrase = body[:split.start()].strip(" ,")
            found = find_date(phrase)
            if found and found[0].strip(" ,") == phrase:
                lead, s = found[1], body[split.end():]
                break
    return s.strip(), lead


def _place_name_ok(name: str) -> bool:
    """'The Hague' is a name, 'The' alone or 'It' is not."""
    words = name.split()
    if words[0] == "The":
        return len(words) > 1
    return words[0] not in NOT_A_SUBJECT


def _place_claims(s: str, sentence: str) -> list[Claim]:
    for pattern, relation in ((_CAPITAL_1, "capital"), (_CAPITAL_2, "capital"),
                              (_CAPITAL_3, "capital"), (_LOCATED, "locatedIn")):
        if m := pattern.match(s):
            subject, value = m["subj"], m["val"]
            if not (_place_name_ok(subject) and _place_name_ok(value)):
                return []
            return [Claim(subject, relation, value, sentence, negated=bool(m["neg"]))]
    return []


def _gap_ok(gap: str) -> bool:
    """Only auxiliaries, negation and capitalised adjectives may stand between subject and verb."""
    return all(w[0].isupper() or w.lower() in _GAP_WORDS for w in re.findall(r"[A-Za-z]+", gap))


def _person_claims(subject: str, rest: str, sentence: str, lead: PartialDate | None) -> list[Claim]:
    hits = list(_TRIGGERS.finditer(rest))
    if not hits or not _gap_ok(rest[:hits[0].start()]):
        return []
    claims: list[Claim] = []
    for i, m in enumerate(hits):
        seg = rest[m.start():hits[i + 1].start() if i + 1 < len(hits) else len(rest)]
        trigger = m.group(1).lower()
        negated = bool(_NEG.search(rest[max(0, m.start() - 20):m.start()]))
        found = find_date(seg)
        if found and _INEXACT.search(seg[:seg.find(found[0])]):
            found = None  # "born after 150 BC" is a comparison, not a date
        if trigger in ("born", "died", "die", "passed away"):
            kind = "birth" if trigger == "born" else "death"
            if found is None and lead is not None and i == 0:
                found = (str(lead), lead)
            if found:
                claims.append(Claim(subject, f"{kind}Date", found[0], sentence, date=found[1], negated=negated))
            if place := _PLACE.search(seg):
                claims.append(Claim(subject, f"{kind}Place", place.group(1), sentence, negated=negated))
            if kind == "death" and not found and not place and seg.strip(" ,;") in ("died", "passed away"):
                claims.append(Claim(subject, "deathDate", "(some date)", sentence, negated=negated, any_value=True))
        elif trigger in ("married", "marry", "wife", "husband"):
            if sp := _SPOUSE.search(seg):
                claims.append(Claim(subject, "spouse", sp.group(1) or sp.group(2), sentence,
                                    event_date=found[1] if found else None, negated=negated))
        elif trigger == "citizen of":
            if c := re.match(rf"citizen of\s+({NAME})", seg):
                claims.append(Claim(subject, "citizenship", c.group(1), sentence,
                                    event_date=found[1] if found else None, negated=negated))
        elif trigger in ("was a", "was an", "is a", "is an"):
            if occ := _OCCUPATION.search(seg):
                words = occ.group(1).split()
                if words and words[-1] not in NOT_OCCUPATIONS:
                    claims.append(Claim(subject, "occupation", " ".join(words), sentence))
    return claims


def extract_claims(text: str) -> list[Claim]:
    """All claims in a paragraph, in reading order. 'He'/'She' refer to the last person."""
    claims: list[Claim] = []
    last_person: str | None = None
    for sentence in split_sentences(text):
        s, lead = _prepare(sentence)
        if not s:
            continue
        if place := _place_claims(s, sentence):
            claims.extend(place)
            continue
        first_word = s.split()[0]
        if first_word in PRONOUNS:
            subject, rest = last_person, s[len(first_word):]
        elif (m := re.match(NAME, s)) and m.group(0).split()[0] not in NOT_A_SUBJECT:
            subject, rest = m.group(0), s[m.end():]
            if subject.endswith(("'s", "’s")):
                continue  # "Maria Theresa's father died ..." is about someone else
        else:
            continue
        if not subject:
            continue
        found = _person_claims(subject, rest, sentence, lead)
        if found:
            claims.extend(found)
            last_person = subject
    return claims
