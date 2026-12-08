# Proposal Text Processing

This project maintains a canonical proposal export and adds a separate processed text view for analysis work.

## Purpose

- `data/processed/proposals.jsonl` remains the primary exported proposal corpus from `scripts/export_proposals.py`.
- `scripts/preprocess_proposals.py` reads that export and adds normalized token fields for text-based analysis.
- The processed output provides a reusable tokenized text representation for analysis workflows.
- Reviewed progress reports are merged into their canonical project record during export, so those reports do not become independent corpus documents. Pitches remain separate.

## Output files

- `data/processed/proposals_preprocessed.jsonl`
  - one processed JSON object per proposal
- `data/processed/corpus_stats.json`
  - corpus-level frequency summaries and token statistics

## Processed record fields

Each record extends the canonical export record with the following fields:

- `tokens`: list of lowercase tokens after normalization and stopword filtering.
- `processed_text`: concatenated token string used for modeling and feature extraction.
- `processed_token_count`: integer count of tokens in the record.

Tokenization uses `project_text` when that field is present. Otherwise, it falls back to the existing `title` plus `description_clean` text. It does not tokenize `clean_text` or append hashtags/URLs from metadata. For merged records, `project_text` consists of the canonical title and cleaned description followed by each distinct cleaned progress-report body in timestamp order, except for report bodies explicitly marked as already represented in the canonical text.

## Example

```json
{
  "submission_id": "6adbb65da8567d79c2f75a5e",
  "title": "Tech Review: Agent Memory and Context",
  "description_raw": "Community: https://textdata.org/community/6abc1276a8567d79c2f6c5f2\n\nPresentation Video: https://mediaspace.illinois.edu/media/t/1_ip2oww7j\n\naidanjs7\n\n#techreview #fa2026",
  "description_clean": "Community: Presentation Video: aidanjs7 techreview fa2026",
  "clean_text": "Tech Review: Agent Memory and Context Community: Presentation Video: aidanjs7 techreview fa2026 #fa2026 #techreview",
  "submission_url": "https://textdata.org/submissions/6adbb65da8567d79c2f75a5e",
  "source_url": "",
  "internal_urls": [
    "https://textdata.org/community/6abc1276a8567d79c2f6c5f2"
  ],
  "external_urls": [
    "https://mediaspace.illinois.edu/media/t/1_ip2oww7j"
  ],
  "external_domains": [
    "mediaspace.illinois.edu"
  ],
  "hashtags": [
    "fa2026",
    "techreview"
  ],
  "time": 1792783965000,
  "type": "submission",
  "community_id": "6a8e5f4ca8567d79c2f60b30",
  "source": "textdata",
  "tokens": [
    "tech",
    "review",
    "agent",
    "memory",
    "context",
    "aidanjs7",
    "techreview",
    "fa2026"
  ],
  "processed_text": "tech review agent memory context aidanjs7 techreview fa2026",
  "processed_token_count": 8
}
```

## Notes

- The tokenizer lowercases text and keeps words and simple hyphenated forms.
- Both corpus preprocessing and runtime query tokenization discard numeric-only tokens while retaining mixed alphanumeric tokens such as `gpt4` and `tf-idf`.
- Corpus preprocessing and Concept Match's query tokenizer share `backend/concept_stopwords.txt`: TextData's `backend/stopwords.txt` plus CS410 template terms (`proposal`, `progress`, `pitch`, `report`, `review`, `tech`, `fa2026`, and a few more). TextData's own search keeps using the unchanged `stopwords.txt`, so these words still work in every other community.
- Tokenization is based on `project_text` when available, otherwise the title and cleaned description. Hashtags and URLs are not appended from metadata, which remains available for retrieval and resource linking.
