# Evaluating search

The proposal commits to comparing our search against a unigram BM25 baseline with P@K, MAP and nDCG
on a team-labeled query set. `scripts/evaluate_rm3.py` runs five systems, and the last two of them again with light stemming:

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
12 queries: 199 pairs (71 zeros, 48 ones, 80 twos), each with a one-line reason in the
`explanation` column. 175 came from the first pool and the stemmed systems; the other 24 were
results that only TextData's own search (section 7) or the merged project corpus brought up.

## 4. Score

Put the labeled file back at `data/eval/pool.tsv`, then:

```bash
python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv
python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv --per-query
```

It prints P@5, P@10, MAP and nDCG@10 for each system, averaged over the labeled queries, plus
`unjudged@10`. If you change a system after pooling, re-run `pool` with `--new-only data/eval/pool.tsv`
and label only the new rows, or unjudged results will count as non-relevant.

**Projects, not submissions.** The exporter merges each progress report into its proposal and drops
one duplicate proposal (`docs/data_schema.md`), so the corpus is 569 projects instead of 590
submissions. Labels given to a merged report still count: they go to its project when the proposal
itself was not judged for that query. In practice every merged report had been labeled the same as
its proposal, so this changes nothing.

## 5. Results

| System | P@5 | P@10 | MAP | nDCG@10 |
| --- | --- | --- | --- | --- |
| BM25 (baseline) | 0.800 | 0.742 | 0.783 | 0.772 |
| BM25+RM3 | 0.800 | 0.750 | 0.833 | 0.806 |
| BM25F | 0.833 | 0.767 | 0.835 | 0.800 |
| BM25F+C | 0.833 | 0.758 | 0.838 | 0.792 |
| BM25F+C+RM3 | 0.867 | 0.792 | 0.867 | 0.853 |
| BM25 + stemming | 0.800 | 0.758 | 0.825 | 0.813 |
| **BM25F+C+RM3 + stemming** (the app) | **0.850** | **0.800** | **0.880** | **0.862** |

Mean over 12 queries on the 569-project corpus; every top-10 result was judged (unjudged@10 = 0).
Progress-report text is searched as part of its project (`search_body` in `backend/app/ir/bm25f.py`).

The full system beats the baseline on every metric (nDCG@10 0.772 to 0.862, MAP 0.783 to 0.880),
but with 12 queries the gaps are modest. The per-query results show where it comes from:

- **Indirect wording gains the most.** "Rocchio query reformulation" goes from 0.34 to 0.54 nDCG@10
  because concept matching links *Rocchio* to the relevance-feedback tag, and "retrieval augmented
  generation with LLMs" from 0.54 to 0.84.
- **Stemming helps queries whose words change form.** "Topic modeling of documents with LDA" goes
  from 0.66 to 0.89 with stemming alone (*modeling*, *models* and *model* now match), and to 0.96 in
  the full system. It hurts "relevance feedback" in the full system (0.90 to 0.73). Overall it adds
  little on top of the full system (nDCG@10 0.853 to 0.862, MAP 0.867 to 0.880).
- **Easy queries are already solved.** Resumes, product reviews, recipes and financial news score
  0.94 or more with plain BM25, so there is little to gain.
- **RM3 can drift.** On "query expansion" plain BM25 scores 0.90 and the unstemmed full system 0.74:
  expansion favors generic search-engine proposals over ones that are about query expansion.

Limits: one labeler, a small query set, and the pool comes from these seven systems plus TextData's
search.

## 6. Concept tags and resource links

Measured before progress reports were merged, on all 590 submissions.

The proposal also promises manual judgments for the concept tags and the resource links.
`scripts/evaluate_tags_links.py` samples what the app shows (a fixed random sample, seed 410):

```bash
python3 scripts/evaluate_tags_links.py sheets   # data/eval/tags_sheet.tsv, data/eval/links_sheet.tsv
python3 scripts/evaluate_tags_links.py score
```

- **Tags:** every shown tag (score at least 0.1) of 20 random tagged proposals, about 68 rows.
  Label `correct` 1 if the tag describes the proposal, 0 if not. Reports precision overall and per tag.
- **Links:** 40 random (proposal, resource) pairs from each proposal's top 3 links. Label 1 if the
  resource would help someone working on that proposal, 0 if not. Reports precision, precision@1
  and precision by link score.

### Results

68 tag rows and 40 link rows, each labeled 1 or 0 with a one-line reason.

| | n | Precision |
| --- | --- | --- |
| Concept tags (all shown) | 68 | **0.43** |
| Resource links (top 3 per proposal) | 40 | **0.68** |
| Resource links, top link only (P@1) | 19 | **0.74** |

**Tags are too generous.** A tag needs only one anchor word, so common words trigger it:
precision is 0.34 with one matched keyword, 0.44 with two and 0.59 with three or more. The broad
tags do worst (evaluation-metrics 0/5, query-expansion 0/5, code-search 0/4, bm25 2/8), while
specific ones are usually right (question-answering, resume-matching, education, rag).

**Links are mostly useful, and the score is a good signal.** Precision is 0.79 for links scoring at
least 0.20 and 0.53 below 0.15.

### Fixes applied

| | Before | After | Change |
| --- | --- | --- | --- |
| Tags shown in the app | 0.43 (68) | 0.52 (33) | show a tag only with two anchor words, or one plus the author's hashtag (score at least 1.5) |
| | | **0.59** (29) | also hide evaluation-metrics unless the title or a hashtag names it (every proposal has an evaluation plan; it was right 0 of 5 times) |
| Links shown in the app | 0.68 (40) | **0.76** (25) | hide links scoring under 0.15 |

Ranking still uses every tag above 0.1, so the search table above is unaffected. Those extra tags
are what lift nDCG@10 on queries worded differently from the proposals: with only the stricter tags,
unstemmed BM25F+C+RM3 fell from 0.851 to 0.819 in the first run. Tags are filtered only where people read them: result
chips, the tag filter and Similar proposals. After the fixes, 387 of 590 proposals show at least one
tag (1.6 on average, down from 3.6), and 178 proposals show at least one link. evaluation-metrics,
which had been the most common tag shown (186 proposals), now appears on 4.

Both thresholds were chosen on these same judged rows, so the "after" numbers are optimistic; a
fresh sample would confirm them. Run `python3 scripts/evaluate_tags_links.py score` to reproduce.

## 7. Compared with TextData's current search

The table above compares our systems with a BM25 baseline we built. To compare with what TextData
users get today, `scripts/textdata_search_run.py` runs the same 12 queries through the app's own
search bar (OpenSearch, restricted to the CS410 community) and saves its top 10 as a run file;
`--run` adds it to the evaluation:

```bash
python3 scripts/textdata_search_run.py
python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv \
    --run data/eval/textdata_search_run.tsv
```

Only the top 10 is saved, so compare P@5, P@10 and nDCG@10 (MAP is cut off for this run).
TextData lists progress reports as separate results; a report counts as its project, and a project
listed twice counts once (6 of its 120 results were reports or duplicates).

| | P@5 | P@10 | nDCG@10 |
| --- | --- | --- | --- |
| TextData search today | **0.867** | 0.692 | 0.743 |
| Concept Match (BM25F+C+RM3 + stemming) | 0.850 | **0.800** | **0.862** |

All results judged. TextData's search finds a strong first few results (P@5 is slightly higher),
but Concept Match ranks better overall and is ahead on all 12 queries by nDCG@10. The biggest gaps
are on queries worded differently from the proposals: "Rocchio query reformulation" (0.54 vs 0.20),
"searching clinical and medical records" (0.84 vs 0.65) and "relevance feedback" (0.73 vs 0.55),
where TextData's search ranks proposals that only share a word such as "query" or "relevance".
The search-bar results were collected once, on the local copy of the CS410 community; rerun
`scripts/textdata_search_run.py` to refresh them.
