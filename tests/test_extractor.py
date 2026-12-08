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


def test_initials_and_joined_names():
    assert triples("Albert S. Ruddy is born on March 24, 1930.") == [("Albert S. Ruddy", "birthDate", "March 24, 1930")]
    assert triples("Sejong the Great died in 1450.") == [("Sejong the Great", "deathDate", "1450")]


def test_leading_date_phrases():
    [claim] = extract_claims("On August 19, 1945, Ian Gillan was born.")
    assert (claim.subject, claim.relation, claim.date) == ("Ian Gillan", "birthDate", PartialDate(1945, 8, 19))
    [claim] = extract_claims("1990 was the year Emma Watson was born.")
    assert (claim.subject, claim.date) == ("Emma Watson", PartialDate(1990))
    [claim] = extract_claims("On 14 March 1879 Albert Einstein was born.")
    assert (claim.subject, claim.date) == ("Albert Einstein", PartialDate(1879, 3, 14))


def test_comparisons_are_not_dates():
    assert triples("Gaius Julius Caesar was born after 150 BC.") == []


def test_dates_without_year_and_decades():
    [claim] = extract_claims("Duff McKagan was born on February 5.")
    assert claim.date == PartialDate(None, 2, 5)
    [claim] = extract_claims("Smriti Mandhana was born in July.")
    assert claim.date == PartialDate(None, 7)
    [claim] = extract_claims("Jeong Hyeong-don was born in the 1970's.")
    assert (claim.date.year, claim.date.precision) == (1970, 8)


def test_negation_is_detected():
    [claim] = extract_claims("Alexandra Daddario was not born on March 16, 1986.")
    assert claim.negated and claim.relation == "birthDate"
    [claim] = extract_claims("Paris is not the capital of Germany.")
    assert claim.negated and (claim.subject, claim.value) == ("Germany", "Paris")


def test_bare_death_claims_any_date():
    [claim] = extract_claims("Amy Winehouse died.")
    assert claim.relation == "deathDate" and claim.any_value


def test_sentences_about_someone_else_give_no_claims():
    assert triples("Stomp the Yard stars an American actress born in San Diego.") == []
    assert triples("The American actor that plays Chumlee was born in 1980.") == []
    assert triples("Maria Theresa's father died in 1740.") == []
    assert triples("Brian De Palma is an American citizen.") == []


def test_appositives_are_skipped():
    assert triples("Sonny Bono, whose full name is Salvatore Phillip Bono, was born on February 16, 1935.") == [
        ("Sonny Bono", "birthDate", "February 16, 1935")]


def test_place_names_starting_with_the():
    assert triples("The University of Illinois at Chicago is located in Jamaica.") == [
        ("The University of Illinois at Chicago", "locatedIn", "Jamaica")]


def test_no_claims_from_opinions_or_noise():
    assert triples("Einstein was the greatest genius who ever lived.") == []
    assert triples("") == []
    assert triples("asdf qwerty 12345") == []
