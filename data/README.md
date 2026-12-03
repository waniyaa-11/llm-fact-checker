# Data

## FEVER (evaluation only)

FEVER is a fact-verification dataset of claims written from Wikipedia, each
labelled `SUPPORTS`, `REFUTES` or `NOT ENOUGH INFO`.

- Website: https://fever.ai/dataset/fever.html
- File we use: the labelled development set,
  https://fever.ai/download/fever/shared_task_dev.jsonl
  Save it in this folder as `data/shared_task_dev.jsonl`.
- Licence: the claims incorporate Wikipedia material and are released under
  the Wikipedia licence terms, otherwise CC BY-SA 3.0
  (https://fever.ai/download/fever/license.html). Cite FEVER in the report:
  Thorne et al., "FEVER: a large-scale dataset for Fact Extraction and
  VERification", NAACL 2018.

We do not need `train.jsonl` (we train nothing) or `wiki-pages.zip` (we use
Wikidata instead of Wikipedia text).

The big `.jsonl` files are ignored by Git, so each team member downloads them.

## Wikidata (the knowledge source)

Queried live through https://query.wikidata.org/sparql; downloaded facts are
kept in `kb/facts.ttl`. Wikidata's data is CC0 (public domain).
