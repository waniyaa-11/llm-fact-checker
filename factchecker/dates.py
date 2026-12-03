"""Dates with a precision (year only, year+month, or full day).

Wikidata stores every date with a precision code. Text written by an LLM also
mixes precisions ("in 1879" vs "on 14 March 1879"). Rule R8 compares two dates
at the coarser of their two precisions, so "1879" matches "1879-03-14".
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

# A date as it appears in English text. Longest forms first.
DATE_PATTERN = (
    rf"(?:\d{{1,2}}\s+(?:{MONTH_RE})\s+\d{{4}}"        # 14 March 1879
    rf"|(?:{MONTH_RE})\s+\d{{1,2}},?\s+\d{{4}}"        # March 14, 1879
    rf"|(?:{MONTH_RE})\s+\d{{4}}"                      # March 1879
    rf"|\b\d{{4}}\b)"                                  # 1879
)


@dataclass(frozen=True)
class PartialDate:
    year: int
    month: int | None = None
    day: int | None = None
    precision: int = 0  # filled in automatically when left at 0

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
        if precision == YEAR:
            return PartialDate(self.year, None, None, YEAR)
        if precision == DECADE:
            return PartialDate(self.year // 10 * 10, None, None, DECADE)
        return PartialDate(self.year // 100 * 100, None, None, CENTURY)

    def key(self) -> tuple[int, int, int]:
        """Sort key; only compare keys of dates with the same precision."""
        return (self.year, self.month or 0, self.day or 0)

    def __str__(self) -> str:
        if self.precision >= DAY:
            return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"
        if self.precision == MONTH:
            return f"{self.year:04d}-{self.month:02d}"
        if self.precision == DECADE:
            return f"{self.year}s"
        if self.precision <= CENTURY:
            return f"{self.year}s (century)"
        return str(self.year)


def coarser(a: PartialDate, b: PartialDate) -> int:
    return min(a.precision, b.precision)


def same_date(claimed: PartialDate, actual: PartialDate) -> tuple[bool, int]:
    """Rule R8: compare at the coarser precision. Returns (equal, precision used)."""
    p = coarser(claimed, actual)
    return claimed.truncate(p) == actual.truncate(p), p


def is_before(a: PartialDate, b: PartialDate) -> bool:
    """True only when `a` is certainly earlier than `b` at their shared precision."""
    p = coarser(a, b)
    return a.truncate(p).key() < b.truncate(p).key()


_DMY = re.compile(rf"^(\d{{1,2}})\s+({MONTH_RE})\s+(\d{{4}})$", re.I)
_MDY = re.compile(rf"^({MONTH_RE})\s+(\d{{1,2}}),?\s+(\d{{4}})$", re.I)
_MY = re.compile(rf"^({MONTH_RE})\s+(\d{{4}})$", re.I)
_Y = re.compile(r"^(\d{4})$")


def _month(name: str) -> int:
    return MONTHS.index(name.lower()) + 1


def parse_text_date(text: str) -> PartialDate | None:
    """Parse a date written in English, e.g. '14 March 1879', 'March 1879', '1879'."""
    s = text.strip()
    if m := _DMY.match(s):
        return PartialDate(int(m[3]), _month(m[2]), int(m[1]))
    if m := _MDY.match(s):
        return PartialDate(int(m[3]), _month(m[1]), int(m[2]))
    if m := _MY.match(s):
        return PartialDate(int(m[2]), _month(m[1]))
    if m := _Y.match(s):
        return PartialDate(int(m[1]))
    return None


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
