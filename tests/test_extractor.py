"""Offline tests for claim extraction (no internet needed)."""
from factchecker.dates import PartialDate
from factchecker.extractor import extract_claims


def triples(text):
    return [(c.subject, c.relation, c.value) for c in extract_claims(text)]


def test_birth_and_death_in_one_sentence():
    assert triples("Albert Einstein was born in Ulm in 1879 and died in Princeton in 1955.") == [
        ("Albert Einstein", "birthDate", "1879"),
        ("Albert Einstein", "birthPlace", "Ulm"),
        ("Albert Einstein", "deathDate", "1955"),
        ("Albert Einstein", "deathPlace", "Princeton"),
    ]


def test_full_dates_are_parsed():
    [claim] = extract_claims("Einstein was born on 14 March 1879.")
    assert claim.relation == "birthDate"
    assert claim.date == PartialDate(1879, 3, 14)


def test_pronoun_refers_to_last_person():
    assert triples("Marie Curie was born in Warsaw. She died in 1934.") == [
        ("Marie Curie", "birthPlace", "Warsaw"),
        ("Marie Curie", "deathDate", "1934"),
    ]


def test_occupation_skips_capitalised_adjectives():
    assert triples("Albert Einstein was a German-born theoretical physicist.") == [
        ("Albert Einstein", "occupation", "theoretical physicist"),
    ]


def test_spouse_with_event_date():
    [claim] = extract_claims("Albert Einstein married Mileva Maric in 1903.")
    assert (claim.relation, claim.value, claim.event_date) == ("spouse", "Mileva Maric", PartialDate(1903))


def test_capital_in_both_word_orders():
    assert triples("Paris is the capital of France.") == [("France", "capital", "Paris")]
    assert triples("The capital of Australia is Sydney.") == [("Australia", "capital", "Sydney")]


def test_located_in():
    assert triples("Ulm is a city in Germany.") == [("Ulm", "locatedIn", "Germany")]


def test_leading_preposition_is_not_the_subject():
    assert triples("In 1905 Einstein was a patent clerk.") == [("Einstein", "occupation", "patent clerk")]


def test_no_claims_from_opinions_or_noise():
    assert triples("Einstein was the greatest genius who ever lived.") == []
    assert triples("") == []
    assert triples("asdf qwerty 12345") == []
