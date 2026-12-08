"""Dates with a precision (century, decade, year, month or day).

Wikidata stores every date with a precision code. Text written by an LLM also
mixes precisions ("in 1879", "in the 1870s", "on 14 March 1879", "in July").
Rule R8 compares two dates at the coarser of their two precisions, so "1879"
matches 1879-03-14 and "the 1970s" matches 1978-05-02. A date without a year
("born on February 5") is compared on month and day only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Wikidata's precision codes
CENTURY, DECADE, YEAR, MONTH, DAY = 7, 8, 9, 10, 11
PRECISION_NAMES = {CENTURY: "century", DECADE: "decade", YEAR: "year", MONTH: "month", DAY: "day"}

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
MONTH_RE = "|".join(m.capitalize() for m in MONTHS)


@dataclass(frozen=True)
class PartialDate:
    year: int | None                 # None for "born on February 5"
    month: int | None = None
    day: int | None = None
    precision: int = 0               # filled in automatically when left at 0

    def __post_init__(self) -> None:
        if self.precision == 0:
            p = DAY if self.day else MONTH if self.month else YEAR
            object.__setattr__(self, "precision", p)

    def truncate(self, precision: int) -> "PartialDate":
        """The same date, keeping only the parts down to `precision`."""
        if precision >= DAY:
            return PartialDate(self.year, self.month, self.day, DAY)
        if precision == MONTH:
            return PartialDate(self.year, self.month, None, MONTH)
        if self.year is None:
            return self
        if precision == YEAR:
            return PartialDate(self.year, None, None, YEAR)
        if precision == DECADE:
            return PartialDate(self.year // 10 * 10, None, None, DECADE)
        return PartialDate(self.year // 100 * 100, None, None, CENTURY)

    def key(self) -> tuple[int, int, int]:
        """Sort key; only compare keys of dates with the same precision."""
        return (self.year or 0, self.month or 0, self.day or 0)

    def __str__(self) -> str:
        if self.year is None:
            month = MONTHS[self.month - 1].capitalize() if self.month else "?"
            return f"{month} {self.day}" if self.day else month
        era = " BC" if self.year < 0 else ""
        year = abs(self.year)
        if self.precision >= DAY:
            return f"{year:04d}-{self.month:02d}-{self.day:02d}{era}"
        if self.precision == MONTH:
            return f"{year:04d}-{self.month:02d}{era}"
        if self.precision == DECADE:
            return f"{year}s{era}"
        if self.precision <= CENTURY:
            return f"{year // 100 + 1}th century{era}"
        return f"{year}{era}"


def compare_dates(claimed: PartialDate, actual: PartialDate) -> tuple[bool | None, int]:
    """Rule R8. Returns (equal?, precision used); equal? is None when the two cannot be compared."""
    if claimed.year is None or actual.year is None:
        if claimed.year is None and actual.year is not None and actual.precision >= claimed.precision:
            same = claimed.month == actual.month and (claimed.day is None or claimed.day == actual.day)
            return same, claimed.precision
        return None, min(claimed.precision, actual.precision)
    p = min(claimed.precision, actual.precision)
    return claimed.truncate(p) == actual.truncate(p), p


def is_before(a: PartialDate, b: PartialDate) -> bool:
    """True only when `a` is certainly earlier than `b` at their shared precision."""
    if a.year is None or b.year is None:
        return False
    p = min(a.precision, b.precision)
    return a.truncate(p).key() < b.truncate(p).key()


# ------------------------------------------------------------ reading text
def _month(name: str) -> int:
    return MONTHS.index(name.lower()) + 1


_ORD = r"(?:st|nd|rd|th)?"
# (pattern, builder) pairs, most specific first; find_date uses the first that matches.
_FORMS = [
    (rf"\b(\d{{1,2}}){_ORD}\s+(?:of\s+)?({MONTH_RE}),?\s+(\d{{3,4}})\b",          # 14 March 1879
     lambda m: PartialDate(int(m[3]), _month(m[2]), int(m[1]))),
    (rf"\b({MONTH_RE})\s+(\d{{1,2}}){_ORD},?\s+(\d{{3,4}})\b",                    # March 14(th), 1879
     lambda m: PartialDate(int(m[3]), _month(m[1]), int(m[2]))),
    (rf"\b({MONTH_RE}),?\s+(?:of\s+)?(\d{{4}})\b",                               # March 1879
     lambda m: PartialDate(int(m[2]), _month(m[1]))),
    (r"\b(\d{1,4})\s*(?:BC|BCE|B\.C\.)",                                         # 44 BC
     lambda m: PartialDate(-int(m[1]))),
    (r"\b(\d{1,2})(?:st|nd|rd|th)\s+century\b",                                  # 20th century
     lambda m: PartialDate((int(m[1]) - 1) * 100, precision=CENTURY)),
    (r"\b(\d{3}0)['’]?s\b",                                                      # 1970s, 1970's
     lambda m: PartialDate(int(m[1]), precision=DECADE)),
    (r"\b(\d{4})\b",                                                             # 1879
     lambda m: PartialDate(int(m[1]))),
    (r"\b(?:in|year)\s+(\d{3})\b",                                               # in 632
     lambda m: PartialDate(int(m[1]))),
    (rf"\b({MONTH_RE})\s+(\d{{1,2}}){_ORD}\b",                                    # February 5
     lambda m: PartialDate(None, _month(m[1]), int(m[2]))),
    (rf"\b(\d{{1,2}}){_ORD}\s+(?:of\s+)?({MONTH_RE})\b",                          # 5 February
     lambda m: PartialDate(None, _month(m[2]), int(m[1]))),
    (rf"\b(?:in|of|during)\s+(?:the\s+month\s+of\s+)?({MONTH_RE})\b",            # in July
     lambda m: PartialDate(None, _month(m[1]))),
]
_FORMS = [(re.compile(p), build) for p, build in _FORMS]


def find_date(text: str) -> tuple[str, PartialDate] | None:
    """The first date mentioned in `text`, as (text as written, parsed date)."""
    for pattern, build in _FORMS:
        if m := pattern.search(text):
            try:
                return m.group(0).strip(), build(m)
            except (ValueError, IndexError):
                continue
    return None


def parse_text_date(text: str) -> PartialDate | None:
    found = find_date(text)
    return found[1] if found else None


# --------------------------------------------------------- Wikidata / RDF
_WD_TIME = re.compile(r"^([+-]?\d+)-(\d\d)-(\d\d)")


def parse_wikidata_date(value: str, precision: int) -> PartialDate | None:
    """Parse a Wikidata time value such as '1879-03-14T00:00:00Z' with its precision code."""
    m = _WD_TIME.match(value)
    if not m:
        return None
    year, month, day = int(m[1]), int(m[2]), int(m[3])
    precision = min(int(precision), DAY)
    if precision >= DAY and month and day:
        return PartialDate(year, month, day, DAY)
    if precision == MONTH and month:
        return PartialDate(year, month, None, MONTH)
    if precision == YEAR:
        return PartialDate(year, None, None, YEAR)
    if precision == DECADE:
        return PartialDate(year, None, None, DECADE)
    return PartialDate(year, None, None, CENTURY)


def to_rdf(d: PartialDate) -> tuple[str, str]:
    """(lexical form, datatype name) used to store the date in RDF.

    day -> xsd:date, month -> xsd:gYearMonth, year -> xsd:gYear.
    Decade/century dates have no XSD type, so they get fc:decade / fc:century.
    """
    year = f"{d.year:04d}" if d.year >= 0 else f"-{abs(d.year):04d}"
    if d.precision >= DAY:
        return f"{year}-{d.month:02d}-{d.day:02d}", "date"
    if d.precision == MONTH:
        return f"{year}-{d.month:02d}", "gYearMonth"
    if d.precision == YEAR:
        return year, "gYear"
    return year, "decade" if d.precision == DECADE else "century"


def from_rdf(lexical: str, datatype: str) -> PartialDate | None:
    """Inverse of to_rdf. `datatype` is the full datatype IRI or its local name."""
    neg = lexical.startswith("-")
    parts = lexical.lstrip("-").split("-")
    try:
        year = -int(parts[0]) if neg else int(parts[0])
        if datatype.endswith("gYearMonth"):
            return PartialDate(year, int(parts[1]))
        if datatype.endswith("gYear"):
            return PartialDate(year)
        if datatype.endswith("decade"):
            return PartialDate(year, precision=DECADE)
        if datatype.endswith("century"):
            return PartialDate(year, precision=CENTURY)
        return PartialDate(year, int(parts[1]), int(parts[2][:2]))
    except (ValueError, IndexError):
        return None
