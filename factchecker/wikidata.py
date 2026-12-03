"""Talking to Wikidata: the public SPARQL endpoint and the entity-search API.

Every response is cached in .cache/wikidata.json, so a query is only sent
once. That keeps us inside Wikidata's rate limits and lets the demo run
again without internet for anything already checked.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import requests

SPARQL_URL = "https://query.wikidata.org/sparql"
API_URL = "https://www.wikidata.org/w/api.php"

# Wikimedia asks every client to send a descriptive User-Agent:
# https://foundation.wikimedia.org/wiki/Policy:User-Agent_policy
# Set FACTCHECKER_USER_AGENT to add your own contact details.
DEFAULT_USER_AGENT = "llm-fact-checker/0.1 (university KRR course project) python-requests"


class WikidataUnavailable(RuntimeError):
    """Wikidata could not be reached (offline, timeout or rate limit)."""


class WikidataClient:
    def __init__(self, cache_path: str | Path = ".cache/wikidata.json",
                 user_agent: str | None = None, offline: bool = False):
        self.cache_path = Path(cache_path)
        self.offline = offline
        self.cache: dict[str, object] = {}
        if self.cache_path.exists():
            try:
                self.cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.cache = {}
        self.session = requests.Session()
        self.session.headers["User-Agent"] = (
            user_agent or os.environ.get("FACTCHECKER_USER_AGENT") or DEFAULT_USER_AGENT)
        self.requests_sent = 0

    # ------------------------------------------------------------------ HTTP
    def _get(self, url: str, params: dict, accept: str = "application/json") -> object:
        key = hashlib.sha1((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
        if key in self.cache:
            return self.cache[key]
        if self.offline:
            raise WikidataUnavailable("offline mode and this query is not in the cache")
        last_error: Exception | None = None
        for attempt in range(4):
            try:
                r = self.session.get(url, params=params, headers={"Accept": accept}, timeout=75)
            except requests.RequestException as e:
                last_error = e
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 500 and "Timeout" in r.text:
                # the query hit Wikidata's 60-second limit; retrying would only time out again
                raise WikidataUnavailable("the query timed out on Wikidata's server")
            if r.status_code == 429 or r.status_code >= 500:
                last_error = WikidataUnavailable(f"HTTP {r.status_code}")
                retry_after = r.headers.get("Retry-After", "")
                time.sleep(min(int(retry_after), 30) if retry_after.isdigit() else 2 ** attempt)
                continue
            if r.status_code >= 400:
                raise WikidataUnavailable(f"HTTP {r.status_code}: {r.text[:200]}")
            data = r.json()
            self.requests_sent += 1
            self.cache[key] = data
            self._save_cache()
            return data
        raise WikidataUnavailable(str(last_error))

    def _save_cache(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cache), encoding="utf-8")
        tmp.replace(self.cache_path)

    # ---------------------------------------------------------------- SPARQL
    def sparql(self, query: str) -> list[dict[str, str]]:
        """Run a SELECT query; each row is {variable: value}."""
        data = self._get(SPARQL_URL, {"query": query, "format": "json"},
                         accept="application/sparql-results+json")
        return [{k: v["value"] for k, v in row.items()} for row in data["results"]["bindings"]]

    def ask(self, query: str) -> bool:
        data = self._get(SPARQL_URL, {"query": query, "format": "json"},
                         accept="application/sparql-results+json")
        return bool(data.get("boolean"))

    # ---------------------------------------------------------------- search
    def search(self, text: str, limit: int = 7) -> list[dict]:
        """Wikidata items whose label or alias matches `text`, best first."""
        data = self._get(API_URL, {
            "action": "wbsearchentities", "search": text, "language": "en",
            "uselang": "en", "type": "item", "limit": limit, "format": "json",
        })
        return data.get("search", [])


def qid_of(uri: str) -> str:
    """'http://www.wikidata.org/entity/Q937' -> 'Q937'."""
    return uri.rsplit("/", 1)[-1]
