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

Judge the proposal, not the ranking; you don't see which system returned it. Paul labeled all
12 queries (162 pairs: 50 zeros, 41 ones, 71 twos), with a one-line reason per row in the
`explanation` column.

## 4. Score

Put the labeled file back at `data/eval/pool.tsv`, then:

```bash
python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv
python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv --per-query
```

It prints P@5, P@10, MAP and nDCG@10 for each system, averaged over the labeled queries, plus
`unjudged@10`. If you change a system after pooling, re-run `pool` to a new file and label only the
new rows, or unjudged results will count as non-relevant.

## 5. Results

| System | P@5 | P@10 | MAP | nDCG@10 |
| --- | --- | --- | --- | --- |
| BM25 (baseline) | 0.800 | 0.742 | 0.804 | 0.781 |
| BM25+RM3 | 0.833 | 0.742 | 0.843 | 0.812 |
| BM25F | 0.833 | 0.775 | 0.857 | 0.811 |
| BM25F+C | 0.833 | 0.767 | 0.867 | 0.807 |
| **BM25F+C+RM3** | **0.850** | **0.792** | **0.872** | **0.851** |

Mean over 12 queries; every top-10 result was judged (unjudged@10 = 0).

The full system beats the baseline on every metric, but with 12 queries the gaps are modest
(+0.07 nDCG@10). The per-query results show where it comes from:

- **Indirect wording gains the most.** "Rocchio query reformulation" goes from 0.34 to 0.60 nDCG@10
  because concept matching links *Rocchio* to the relevance-feedback tag. "Retrieval augmented
  generation with LLMs" goes from 0.54 to 0.83.
- **Easy queries are already solved.** Resumes, product reviews, legal search and financial news
  score near 1.0 with plain BM25, so there is little to gain.
- **RM3 can drift.** On "query expansion" the full system drops from 0.74 to 0.60: expansion favors
  generic search-engine proposals, such as a book recommender and a finance Q&A engine. Concept matching alone also hurt "recipe recommendation"
  (0.96 to 0.80), though adding RM3 brought it back to 0.92.

Limits: one labeler, a small query set, and the pool comes from these same five systems.
