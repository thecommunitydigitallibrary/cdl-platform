# Evaluating search

The proposal commits to comparing our search against a unigram BM25 baseline with P@K, MAP and nDCG
on a team-labeled query set. `scripts/evaluate_rm3.py` runs five systems:

| System | What it is |
| --- | --- |
| BM25 | Unigram BM25 over title + description (baseline) |
| BM25+RM3 | BM25 with RM3 query expansion |
| BM25F | Field-weighted BM25: title x3, hashtags x2, description x1 |
| BM25F+C | BM25F plus CS410 concept matching: the query is mapped to concept tags (e.g. "Rocchio" -> relevance-feedback) and tags are searched as a field (x1.5) |
| BM25F+C+RM3 | BM25F+C with RM3 expansion |

## 1. Queries

`eval/queries.tsv` has 12 queries: some name a concept directly ("query expansion"), some use
other words for it ("Rocchio query reformulation"), and some are application areas ("legal document
search"). Add rows if you like; keep the `query_id` unique.

## 2. Build the judging pool

```bash
python3 scripts/evaluate_rm3.py pool --queries eval/queries.tsv --output data/eval/pool.tsv
```

This takes each system's top 10 for every query and writes the union (about 160 rows) with the
title, a snippet and the TextData link. `data/` is gitignored on purpose: the pool quotes other
students' proposals, so share it privately (e.g. as a Google Sheet), not in the public repo.

## 3. Label

Fill in `relevance` for each row:

- **2** highly relevant: the proposal is mainly about what the query asks for
- **1** relevant: the topic is a real part of the proposal
- **0** not relevant: it only mentions the words, or is about something else

Judge the proposal, not the ranking; you don't see which system returned it. Split by query:

| Queries | Labeler |
| --- | --- |
| q01-q03 | Paul |
| q04-q06 | Albert |
| q07-q09 | Yongsang |
| q10-q12 | Sang |

## 4. Score

Put the labeled file back at `data/eval/pool.tsv`, then:

```bash
python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv
python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv --per-query
```

It prints P@5, P@10, MAP and nDCG@10 for each system, averaged over the labeled queries, plus
`unjudged@10`. If you change a system after pooling, re-run `pool` to a new file and label only the
new rows, or unjudged results will count as non-relevant.
