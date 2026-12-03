"""LLM Hallucination Fact-Checker: checks factual claims against Wikidata with explicit rules."""
from .pipeline import CheckResult, FactChecker

__all__ = ["CheckResult", "FactChecker"]
