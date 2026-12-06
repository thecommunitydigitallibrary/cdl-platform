# Concept Match in the TextData app

The **Concept Match** page (`/concept-match`, linked in the header) searches the CS410 proposals
with the team's IR pipeline and shows, for each result:

- the **field-weighted BM25 (BM25F)** score and which fields the query matched (title, hashtag, concept tag, description)
- its **LDA concept tags** (tags scoring under 0.1 are hidden); click a tag to filter by it
- **related resources** from resource linking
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

1. Build the data (once, and after the data changes):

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

   Outside Docker, the API reads `data/processed` at the repo root. `CONCEPT_MATCH_DATA_DIR`
   overrides the location.

3. Rebuild and start: `docker compose up -d --build api website`, then log in and open
   **Concept Match** in the header.

The index is built once per API process (about 0.1 s for 590 proposals). Restart the `api`
container after regenerating the data.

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
cd backend && python -m pytest tests/test_bm25f.py tests/test_concepts.py tests/test_concept_search.py
```
