"""Web interface. Run with:  streamlit run app.py"""
import streamlit as st

from factchecker import FactChecker
from factchecker.rules import CONTRADICTED, RULES, SUPPORTED, UNVERIFIABLE

st.set_page_config(page_title="LLM Hallucination Fact-Checker", layout="wide")

EXAMPLE = (
    "Albert Einstein was born in Germany in 1879. He was a German-born theoretical physicist. "
    "He married Mileva Maric in 1960. Einstein died in Princeton in 1965. "
    "Berlin is the capital of France."
)
COLOURS = {SUPPORTED: "green", CONTRADICTED: "red", UNVERIFIABLE: "orange"}


@st.cache_resource
def get_checker() -> FactChecker:
    return FactChecker()


checker = get_checker()

st.title("LLM Hallucination Fact-Checker")
st.caption("Paste a paragraph written by an LLM. Each factual claim is extracted as a triple, "
           "checked against Wikidata, and labelled by explicit reasoning rules.")

text = st.text_area("Paragraph to check", EXAMPLE, height=140)

if st.button("Check facts", type="primary"):
    with st.spinner("Extracting claims and querying Wikidata..."):
        results = checker.check(text)
    if not results:
        st.info("No checkable claims found. Supported claims are about people (birth, death, "
                "occupation, spouse, citizenship) and places (capital, located in).")
    else:
        cols = st.columns(3)
        for col, label in zip(cols, (SUPPORTED, CONTRADICTED, UNVERIFIABLE)):
            col.metric(label.capitalize(), sum(r.verdict.label == label for r in results))
        for r in results:
            colour = COLOURS[r.verdict.label]
            negated = "NOT " if r.claim.negated else ""
            title = (f":{colour}[**{r.verdict.label}**]  {negated}{r.claim.subject} - "
                     f"{r.relation.label} - {r.claim.value}")
            with st.expander(title, expanded=r.verdict.label != SUPPORTED):
                st.markdown(f"**Sentence:** {r.claim.sentence}")
                st.markdown(f"**Triple:** `{r.claim}`")
                if r.subject:
                    st.markdown(f"**Subject in Wikidata:** [{r.subject}]({r.subject.url})")
                if r.verdict.interpreted_as:
                    st.markdown(f"**Value read as:** [{r.verdict.interpreted_as}]({r.verdict.interpreted_as.url})")
                st.markdown(f"**Rules fired:** {', '.join(r.verdict.rules)}")
                st.markdown(f"**Why:** {r.verdict.explanation}")
                if r.verdict.evidence:
                    st.markdown("**Evidence:**\n" + "\n".join(f"- {e}" for e in r.verdict.evidence))

with st.sidebar:
    st.header("Knowledge base")
    for name, count in checker.kb.stats().items():
        st.write(f"{name}: **{count}**")
    st.header("Rules")
    for rule_id, description in RULES.items():
        st.markdown(f"**{rule_id}** {description}")
