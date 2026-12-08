# TextData Proposal Export Schema

This project exports a normalized proposal dataset from the raw TextData snapshot so the team can use it for BM25, topic modeling, query expansion, and resource linking.

## Core output file

- `data/processed/proposals.jsonl`
- One JSON object per line
- Each line is a single proposal record

## Required fields

Each exported project record includes the following fields. A proposal with a reviewed progress report is represented by one canonical record; pitches remain separate documents. Truly ambiguous records are left unchanged.

- `submission_id`: string. Stable unique identifier for the proposal.
- `title`: string. Cleaned proposal title.
- `description_raw`: string. Original `description` text from the snapshot.
- `description_clean`: string. Description text after cleaning and whitespace normalization.
- `clean_text`: string. Legacy cleaned text for the canonical source submission; preprocessing uses `project_text` when present instead.
- `submission_url`: string. TextData submission URL.
- `source_url`: string. Source URL from the author, if present.
- `internal_urls`: array of strings. TextData/internal links extracted from the proposal.
- `external_urls`: array of strings. External links extracted from the proposal.
- `external_domains`: array of strings. Distinct external hostnames.
- `hashtags`: array of strings. Hashtags extracted from title and description.
- `time`: integer or null. Raw submission timestamp in milliseconds.
- `type`: string. Submission category, typically `"submission"`.
- `community_id`: string. Community ID propagated from the top-level snapshot metadata.
- `source`: string. Source label, always `"textdata"` in this export.
- `raw_text_for_indexing`: string. Combined text used for a fallback index. On merged records it is rebuilt from `project_text` and the unioned internal and external URLs.
- `source_submission_ids`: array of strings, present on merged projects. The canonical proposal ID comes first, followed by incorporated progress-report IDs in timestamp order.
- `progress_reports`: array of objects, present on merged projects. Each object preserves the report's ID, title, time, raw and cleaned descriptions, submission/source URLs, extracted URL/domain and hashtag metadata, and source metadata (`type`, `community_id`, and `source`). A reviewed duplicate report includes `duplicate_of`; both IDs remain in `source_submission_ids`, but its body is included only once in `project_text`. A report already represented in the canonical text is marked `text_already_in_canonical` and retained as metadata without appending its body again.
- `duplicate_submission_ids`: array of strings, present when duplicate non-report submissions were removed from the top-level corpus. These IDs are provenance only and are not added to `source_submission_ids` or `project_text`.
- `project_text`: string, present on merged projects. It contains the canonical title and cleaned description, followed by each distinct non-empty cleaned report body in timestamp order, excluding reports already represented in the canonical text. Hashtag and URL metadata are not appended. Original canonical `title`, `description_raw`, and `description_clean` remain unchanged.

## Edge cases handled

The exporter explicitly handles the following issues so the dataset is consistent for downstream IR and mining tasks:

- Reviewed proposal/report ID mappings are used; titles are not fuzzy-matched.
- Successfully assigned progress-report rows are removed from the top-level corpus after their metadata and text are merged.
- If a mapped canonical record is absent, its report remains an independent row and is counted as unmatched. Missing mapped report IDs are reported without changing the canonical record.
- Already-combined records and pitches are not merged. Ambiguous records, including Data Scout in the reviewed snapshot, remain unchanged and are reported.
- The canonical proposal keeps its `submission_url` and `source_url`. URL/domain/hashtag arrays are deduplicated unions of canonical and incorporated report metadata; report-specific URLs remain available in `progress_reports`.
- Duplicate non-report submissions are removed from the top-level corpus and listed in `duplicate_submission_ids`.

- Null or missing `description`: converted to an empty string instead of crashing the export.
- Markdown links like `[text](url)`: the visible text is kept; the URL itself is stripped out of `description_clean` and `clean_text`.
- Plain URLs embedded in the description: removed from the cleaned text but preserved in `internal_urls` or `external_urls` arrays.
- URLs from `source_url`: included in URL extraction even when they are not repeated in the description body.
- Duplicate URLs: deduplicated via a set before saving to the final JSON object.
- Duplicate hashtags: deduplicated and lowercased before saving.
- Hyphenated hashtags such as `#information-retrieval` and `#query-expansion`: preserved correctly.
- Mixed casing / whitespace differences: whitespace is normalized, hashtags are lowercased, and domain names are lowercased.
- Records with no URLs or hashtags: still exported normally; those lists simply remain empty arrays.
- Records with no `source_url`: saved as an empty string instead of `null`.
- Records where the title or description is blank: exported with empty strings, but the record stays in the dataset so the team can still inspect missing metadata.
- Internal vs external URL classification: any URL whose host is exactly `textdata.org` or ends with `.textdata.org` is assigned to `internal_urls`; all other URLs are assigned to `external_urls`.

## Example

This is a real record from `data/processed/proposals.jsonl` and includes both a non-empty internal URL list and a compressed external URL list:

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
  "raw_text_for_indexing": "Tech Review: Agent Memory and Context Community: Presentation Video: aidanjs7 techreview fa2026 https://textdata.org/community/6abc1276a8567d79c2f6c5f2 https://mediaspace.illinois.edu/media/t/1_ip2oww7j"
}
```

This example is useful because it shows the two important patterns we expect in the data:

- `internal_urls` is not empty, because the proposal references a TextData community page.
- `external_urls` is compressed to a single deduplicated value, which is easier for downstream resource-linking and topic matching.

The exporter summary reports raw and final row counts, matched report rows, merged project rows, duplicate report and proposal rows, report bodies already represented in canonical text, unmatched reports, and ambiguous records. For the reviewed 590-row snapshot, the expected final corpus is 569 documents after removing 20 assigned report rows and one duplicate proposal; Data Scout remains unchanged and is reported as ambiguous.
