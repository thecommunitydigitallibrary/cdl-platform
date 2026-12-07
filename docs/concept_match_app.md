# Concept Match in the TextData app

The **Concept Match** page (`/concept-match`, linked in the header, and reachable from the
"Search CS410 Proposals by Concept" box on the homepage) searches the CS410 proposals
with the team's IR pipeline and shows, for each result:

- the **field-weighted BM25 (BM25F)** score and which fields the query matched (title, hashtag, concept tag, description)
- its **concept tags** (only those with at least two anchor words or the author's hashtag, score 1.5+);
  click a tag to filter by it. Ranking uses every tag above 0.1; see docs/evaluation.md
- **related resources** from resource linking (cosine score 0.15 or higher)
- a **Similar proposals** button that finds proposals covering the same concepts

Two switches control the query. **Match CS410 concepts** (on by default) maps the query to concept
tags, e.g. *Rocchio* -> *relevance-feedback*, so proposals tagged with that concept are found even if
they never use the query's words; the page lists the concepts it matched. **Expand query with RM3**
adds related terms and lists them.

## Ranking: BM25F

`backend/app/ir/bm25f.py` scores each proposal over four fields with their own weight and length
normalisation, combined before BM25 saturation (Robertson & Zaragoza, 2009):

| Field | Weight | b |
| --- | --- | --- |
| title | 3.0 | 0.3 |
| hashtags (hyphens split, so `#information-retrieval` matches "information retrieval") | 2.0 | 0.3 |
| concept tags (LDA tags scoring at least 0.1, as whole tokens like `relevance-feedback`) | 1.5 | 0 |
| description | 1.0 | 0.75 |

## Concept matching

`backend/app/ir/concepts.py` maps a query to CS410 concepts using the taxonomy in
`backend/app/lda/tagger.py` (read from source, so search doesn't need tomotopy). A query matches a
concept when it names it ("relevance feedback"), hits two of its anchor keywords ("topic model"), or
hits one rare anchor that appears in at most 5% of proposals ("Rocchio"). The matched tags are added
to the query and reach proposals through the tags field.

`BM25FIndex` has the same methods as `BM25Index`, so RM3 runs on top of it unchanged. Compare the two
rankers from the command line:

```bash
python3 scripts/bm25f_search.py "relevance feedback"
python3 scripts/bm25f_search.py "Rocchio" --concepts
python3 scripts/bm25f_search.py "topic model" --concepts --rm3 --title-weight 4
```

## Running it

1. Build the offline data once (it supplies LDA tags and resource links, and the evaluation uses it):

   ```bash
   python3 scripts/export_proposals.py
   python3 scripts/preprocess_proposals.py
   python3 scripts/train_lda.py --k 10
   python3 scripts/link_resources.py          # optional: related resources
   ```

2. Let the API container read `data/`. In `docker-compose.yml`, add to the `api` service:

   ```yaml
   volumes:
       - ./data:/docker-flask/data:ro
   ```

3. Rebuild and start: `docker compose up -d --build api website`, then log in and open
   **Concept Match** in the header.

## Live data

Inside the app, Concept Match reads the CS410 proposals straight from TextData's MongoDB
(`backend/app/ir/live_corpus.py`), not from the snapshot files. Every 30 seconds it re-reads the
community's submissions and rebuilds the index (about 0.1 s) if anything was added, edited or
deleted, so new proposals are searchable within a minute without re-running the pipeline.

- **Community:** `CONCEPT_MATCH_COMMUNITY_ID` if set, else textdata.org's CS410 community, else the
  local copy that `scripts/load_snapshot.py` creates ("CS410 Fall 2026 (local)").
- **Concept tags:** proposals the offline LDA pipeline already tagged keep those tags (matched by
  id, or by title and description when a local copy has different ids). Newer proposals are tagged
  with the tagger's keyword and hashtag signals; the LDA topic term adds at most about 0.03 to a
  tag's score, so the tags come out the same. Re-run the pipeline occasionally to refresh LDA tags
  and resource links.
- **Projects, not submissions:** progress reports are folded into their proposal, and the one
  duplicate proposal into its original, using the reviewed mapping that `scripts/export_proposals.py`
  writes into the processed files. Reports are matched by id, or by title and description on a
  local copy whose ids differ; the duplicate proposal is matched by id only. Live search on
  textdata.org therefore indexes the same 569 project documents as the evaluation (570 on a local
  copy, where the duplicate stays). A report goes into
  its project's description field for BM25F (`search_body` in `bm25f.py`), never its title, so the
  title still counts once. A report whose proposal isn't in the community stays a result of its own,
  and reports submitted after the last export aren't merged until the mapping is updated.
- **Fallback:** with no CS410 community in the database, the database unreachable, or
  `CONCEPT_MATCH_SOURCE=files`, it uses the files in `data/processed` as before. The evaluation
  always uses the files, so its numbers stay reproducible.
- `CONCEPT_MATCH_REFRESH_SECONDS` changes the 30-second check.

## Tags on submit, and in the export

When someone submits or edits a proposal in the CS410 community, the API tags it right away
(`tag_submission` in `live_corpus.py`) and stores `concept_tag_details` (every scored concept) and
`concept_tags` (the ones shown) on the submission. Submissions to other communities are not tagged.

TextData's JSON export (`GET /api/search/export`) now adds `concept_tags` and up to three
`related_resources` to each CS410 submission in the results.

## API

All endpoints require the usual `Authorization` token.

| Endpoint | Parameters | Returns |
| --- | --- | --- |
| `GET /api/concept-match/search` | `query`, `k` (default 10), `rm3=1`, `concepts=0` to turn off concept matching, `tag` | `terms`, `concepts`, `expansion_terms`, `results` |
| `GET /api/concept-match/similar` | `id` (submission id), `k` (default 5) | `results` |
| `GET /api/concept-match/tags` | none | `tags` (tag, count), `proposals` |

Each result has `submission_id`, `title`, `snippet`, `score`, `url`, `hashtags`, `concept_tags`,
`related_resources` and `matched_fields`.

## Evaluation

See `docs/evaluation.md` for comparing BM25, BM25F and concept matching with P@K, MAP and nDCG.

## Tests

```bash
cd backend && python -m pytest tests/test_bm25f.py tests/test_concepts.py tests/test_concept_search.py tests/test_live_corpus.py
```
