#!/usr/bin/env python3
"""Export a normalized JSONL dataset for TextData proposals.

Usage:
    python3 scripts/export_proposals.py
    python3 scripts/export_proposals.py --input data/cs410_snapshot.json --output data/processed/proposals.jsonl
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse


URL_RE = re.compile(r"https?://[^\s)\]>\}\"']+|www\.[^\s)\]>\}\"']+")
HASHTAG_RE = re.compile(r"#([A-Za-z0-9_-]+)")

PROPOSAL_REPORTS = {
    "6acad4d0a8567d79c2f71089": ("6b13adad05a9aea9650a7bee",),
    "6acc355da8567d79c2f72a69": ("6b08a20105a9aea9650a6a25",),
    "6acc400da8567d79c2f72e85": ("6b04969c05a9aea9650a6639",),
    "6acc3b12a8567d79c2f72c7f": ("6b0456a705a9aea9650a657e",),
    "6acc71cba8567d79c2f73b8e": (
        "6b03d38705a9aea9650a642c",
        "6b03d06205a9aea9650a62f1",
    ),
    "6ac878e0a8567d79c2f6f7e1": ("6b03d27d05a9aea9650a63b1",),
    "6acc0f07a8567d79c2f721de": ("6b03cb5b05a9aea9650a6216",),
    "6acc4d0ea8567d79c2f7336a": ("6b03ca3305a9aea9650a61e5",),
    "6ac84b48a8567d79c2f6f696": ("6b03c43b05a9aea9650a6135",),
    "6acc5627a8567d79c2f73709": ("6b03c1a805a9aea9650a60a8",),
    "6acc44a0a8567d79c2f73001": ("6b03affc05a9aea9650a5de4",),
    "6acc5fc7a8567d79c2f739b1": ("6b03a96f05a9aea9650a5cde",),
    "6acbea27a8567d79c2f71d8a": ("6b03a2de05a9aea9650a5b84",),
    "6acc6370a8567d79c2f73a1a": ("6b03995105a9aea9650a5a1e",),
    "6acafdf1a8567d79c2f71342": ("6b038f5305a9aea9650a5910",),
    "6acc548ea8567d79c2f73693": ("6b03697605a9aea9650a5355",),
    "6acab90ca8567d79c2f70f04": ("6b03569505a9aea9650a50e1",),
    "6acc5139a8567d79c2f734f7": ("6b02149e05a9aea9650a42b1",),
    "6ac2fc1ca8567d79c2f6d8a3": ("6b0482b105a9aea9650a65e8",),
}
DUPLICATE_REPORTS = {"6b03d06205a9aea9650a62f1": "6b03d38705a9aea9650a642c"}
DUPLICATE_PROPOSALS = {"6acc548ea8567d79c2f73693": ("6acc58afa8567d79c2f737fd",)}
AMBIGUOUS_SUBMISSION_IDS = frozenset({"6b132f5805a9aea9650a79bf"})
REPORT_TEXT_ALREADY_IN_CANONICAL = frozenset({"6b0482b105a9aea9650a65e8"})

PROGRESS_REPORT_FIELDS = (
    "submission_id",
    "title",
    "time",
    "description_raw",
    "description_clean",
    "submission_url",
    "source_url",
    "internal_urls",
    "external_urls",
    "external_domains",
    "hashtags",
    "type",
    "community_id",
    "source",
)


def normalize_whitespace(text: str) -> str:
    """Normalize whitespace in text.

    Input: a string containing arbitrary whitespace.
    Output: the same text with all whitespace collapsed to single spaces and trimmed.
    """
    return re.sub(r"\s+", " ", text or "").strip()


def strip_markdown_links(text: str) -> str:
    """Remove Markdown links while preserving the visible link text.

    Input: a string that may contain markdown-style links such as [label](url).
    Output: the same text with link syntax removed and visible text retained.
    """
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text or "")
    text = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", text)
    return text


def clean_description(raw_description: str | None) -> str:
    """Clean a raw proposal description for indexing and downstream text processing.

    Input: a raw description string from the TextData snapshot.
    Output: a lower-noise string with markdown, URLs, and extra whitespace removed.
    """
    if raw_description is None:
        return ""
    text = str(raw_description)
    text = strip_markdown_links(text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"www\.\S+", " ", text)
    text = text.replace("\r", "\n")
    text = re.sub(r"[#*_`>]", " ", text)
    text = re.sub(r"\n+", " ", text)
    text = normalize_whitespace(text)
    return text


def extract_urls(text: str | None) -> list[str]:
    """Extract all URL-like strings from a text field.

    Input: a string containing text that may include URLs.
    Output: a sorted list of unique URLs with trailing punctuation removed.
    """
    if not text:
        return []
    matches = URL_RE.findall(str(text))
    urls = []
    for match in matches:
        cleaned = match.rstrip(".,;:!?)]}\"'")
        if cleaned:
            urls.append(cleaned)
    return sorted(set(urls))


def extract_hashtags(text: str | None) -> list[str]:
    """Extract hashtags from a text field.

    Input: a string that may contain hashtags such as #bm25 or #information-retrieval.
    Output: a sorted list of unique lowercase hashtag values without the # symbol.
    """
    if not text:
        return []
    tags = HASHTAG_RE.findall(str(text))
    return sorted(set(tag.lower() for tag in tags))


def classify_url(url: str) -> str:
    """Classify a URL as internal or external to TextData.

    Input: a URL string.
    Output: either "internal" if it belongs to textdata.org, otherwise "external".
    """
    host = urlparse(url).netloc.lower().split(":")[0]
    if host == "textdata.org" or host.endswith(".textdata.org"):
        return "internal"
    return "external"


def build_clean_text(title: str, description_text: str, hashtags: list[str]) -> str:
    """Construct the final cleaned proposal text for downstream processing.

    Input: a title, a cleaned description, and a list of hashtags.
    Output: a single normalized text string that includes the title, description, and hashtags.
    """
    parts = [title, description_text]
    if hashtags:
        parts.append(" ".join(f"#{tag}" for tag in hashtags))
    return normalize_whitespace(" ".join(p for p in parts if p))


def normalize_submission(raw: dict, community_id: str = "") -> dict:
    """Normalize one raw TextData submission into the export schema.

    Input: one raw submission dictionary from the snapshot JSON.
    Output: a cleaned dictionary with standardized fields for indexing and modeling.
    """
    submission_id = raw.get("submission_id") or raw.get("id") or ""
    title = (raw.get("title") or "").strip()
    description_raw = raw.get("description") or ""
    description_clean = clean_description(description_raw)
    title_clean = normalize_whitespace(strip_markdown_links(title))
    source_url = (raw.get("source_url") or "").strip()

    all_urls = extract_urls(f"{title} {description_raw} {source_url}")
    internal_urls = [u for u in all_urls if classify_url(u) == "internal"]
    external_urls = [u for u in all_urls if classify_url(u) == "external"]

    combined_text = " ".join([
        title_clean,
        description_clean,
        " ".join(internal_urls),
        " ".join(external_urls),
    ])
    hashtags = extract_hashtags(f"{title} {description_raw}")

    time_value = raw.get("time")
    if time_value is None or time_value == "":
        time_value = ""
    elif isinstance(time_value, str):
        stripped = time_value.strip()
        if stripped.isdigit():
            time_value = int(stripped)

    return {
        "submission_id": str(submission_id),
        "title": title_clean,
        "description_raw": str(description_raw).strip(),
        "description_clean": description_clean,
        "clean_text": build_clean_text(title_clean, description_clean, hashtags),
        "submission_url": (raw.get("submission_url") or "").strip(),
        "source_url": source_url,
        "internal_urls": sorted(set(internal_urls)),
        "external_urls": sorted(set(external_urls)),
        "external_domains": sorted({urlparse(u).netloc.lower() for u in external_urls if urlparse(u).netloc}),
        "hashtags": hashtags,
        "time": time_value,
        "type": raw.get("type") or "submission",
        "community_id": raw.get("community_id") or community_id,
        "source": raw.get("source") or "textdata",
        "raw_text_for_indexing": normalize_whitespace(combined_text),
    }


def _report_sort_key(report: dict) -> tuple[int, float | str, str]:
    time_value = report.get("time")
    submission_id = str(report.get("submission_id") or "")
    try:
        return (0, float(time_value), submission_id)
    except (TypeError, ValueError):
        return (1, str(time_value or ""), submission_id)


def build_project_text(canonical: dict, reports: list[dict]) -> str:
    """Combine canonical project text with distinct report bodies not already represented."""
    parts = [
        (canonical.get("title") or "").strip(),
        (canonical.get("description_clean") or "").strip(),
    ]
    report_ids = {report.get("submission_id") for report in reports}
    seen_bodies: set[str] = set()

    for report in sorted(reports, key=_report_sort_key):
        report_id = str(report.get("submission_id") or "")
        if report_id in REPORT_TEXT_ALREADY_IN_CANONICAL:
            continue
        duplicate_of = DUPLICATE_REPORTS.get(report_id)
        if duplicate_of and duplicate_of in report_ids:
            continue
        body = (report.get("description_clean") or "").strip()
        if body and body not in seen_bodies:
            parts.append(body)
            seen_bodies.add(body)

    return normalize_whitespace(" ".join(part for part in parts if part))


def _progress_report_metadata(report: dict) -> dict:
    metadata = {field: report.get(field) for field in PROGRESS_REPORT_FIELDS}
    report_id = str(report.get("submission_id") or "")
    duplicate_of = DUPLICATE_REPORTS.get(report_id)
    if duplicate_of:
        metadata["duplicate_of"] = duplicate_of
    if report_id in REPORT_TEXT_ALREADY_IN_CANONICAL:
        metadata["text_already_in_canonical"] = True
    return metadata


def merge_progress_reports(records: list[dict]) -> tuple[list[dict], dict]:
    """Merge only reviewed report IDs into their canonical project records."""
    records_by_id = {str(record.get("submission_id") or ""): record for record in records}
    reports_by_project: dict[str, list[dict]] = {}
    unmatched_report_ids: set[str] = set()
    missing_report_ids = {
        report_id
        for canonical_id, report_ids in PROPOSAL_REPORTS.items()
        if canonical_id in records_by_id
        for report_id in report_ids
        if report_id not in records_by_id
    }

    for canonical_id, report_ids in PROPOSAL_REPORTS.items():
        present_reports = [
            records_by_id[report_id]
            for report_id in report_ids
            if report_id in records_by_id
        ]
        if canonical_id not in records_by_id:
            unmatched_report_ids.update(report["submission_id"] for report in present_reports)
        elif present_reports:
            reports_by_project[canonical_id] = present_reports

    duplicate_ids_by_project = {
        canonical_id: [
            duplicate_id
            for duplicate_id in duplicate_ids
            if duplicate_id in records_by_id
        ]
        for canonical_id, duplicate_ids in DUPLICATE_PROPOSALS.items()
        if canonical_id in records_by_id
    }
    missing_duplicate_submission_ids = sorted({
        duplicate_id
        for canonical_id, duplicate_ids in DUPLICATE_PROPOSALS.items()
        if canonical_id in records_by_id
        for duplicate_id in duplicate_ids
        if duplicate_id not in records_by_id
    })

    removed_ids = {
        report["submission_id"]
        for reports in reports_by_project.values()
        for report in reports
    }
    removed_ids.update(
        duplicate_id
        for duplicate_ids in duplicate_ids_by_project.values()
        for duplicate_id in duplicate_ids
    )
    merged_records = []

    for record in records:
        submission_id = str(record.get("submission_id") or "")
        if submission_id in removed_ids:
            continue

        reports = reports_by_project.get(submission_id)
        duplicate_ids = duplicate_ids_by_project.get(submission_id)
        if not reports and not duplicate_ids:
            merged_records.append(record)
            continue

        merged_record = dict(record)
        if reports:
            ordered_reports = sorted(reports, key=_report_sort_key)
            merged_record["source_submission_ids"] = [
                submission_id,
                *(report["submission_id"] for report in ordered_reports),
            ]
            merged_record["progress_reports"] = [
                _progress_report_metadata(report) for report in ordered_reports
            ]
            merged_record["project_text"] = build_project_text(record, ordered_reports)
            for field in ("hashtags", "internal_urls", "external_urls", "external_domains"):
                merged_record[field] = sorted({
                    value
                    for source in [record, *ordered_reports]
                    for value in source.get(field, [])
                })
            merged_record["raw_text_for_indexing"] = normalize_whitespace(" ".join([
                merged_record["project_text"],
                *merged_record["internal_urls"],
                *merged_record["external_urls"],
            ]))

        if duplicate_ids:
            merged_record["duplicate_submission_ids"] = sorted(duplicate_ids)

        merged_records.append(merged_record)

    ambiguous_records = [
        {"submission_id": record["submission_id"], "title": record["title"]}
        for record in records
        if record.get("submission_id") in AMBIGUOUS_SUBMISSION_IDS
    ]
    duplicate_report_rows = sum(
        1
        for reports in reports_by_project.values()
        for report in reports
        if report.get("submission_id") in DUPLICATE_REPORTS
    )
    duplicate_submission_rows = sum(len(ids) for ids in duplicate_ids_by_project.values())
    stats = {
        "matched_report_rows": sum(len(reports) for reports in reports_by_project.values()),
        "merged_project_rows": len(reports_by_project),
        "duplicate_report_rows": duplicate_report_rows,
        "duplicate_submission_rows": duplicate_submission_rows,
        "duplicate_rows": duplicate_report_rows + duplicate_submission_rows,
        "report_text_already_in_canonical_rows": sum(
            1
            for reports in reports_by_project.values()
            for report in reports
            if report.get("submission_id") in REPORT_TEXT_ALREADY_IN_CANONICAL
        ),
        "unmatched_report_rows": len(unmatched_report_ids),
        "ambiguous_rows": len(ambiguous_records),
        "missing_report_ids": sorted(missing_report_ids),
        "unmatched_report_ids": sorted(unmatched_report_ids),
        "missing_duplicate_submission_ids": missing_duplicate_submission_ids,
        "ambiguous_records": ambiguous_records,
    }
    return merged_records, stats


def export_jsonl(input_path: Path, output_path: Path) -> dict:
    """Export the raw snapshot into a normalized JSONL dataset.

    Input: a path to the JSON snapshot file.
    Output: a dictionary containing export counts and a written JSONL file at output_path.
    """
    with input_path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    community_id = payload.get("community_id", "") if isinstance(payload, dict) else ""
    rows = payload.get("data", []) if isinstance(payload, dict) else payload
    normalized = [normalize_submission(row, community_id=community_id) for row in rows]
    merged, merge_stats = merge_progress_reports(normalized)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for row in merged:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    stats = {
        "total_rows": len(rows),
        "exported_rows": len(merged),
        "rows_removed": len(normalized) - len(merged),
        "rows_with_description": sum(1 for row in merged if (row["description_raw"] or row["description_clean"])),
        "rows_with_external_urls": sum(1 for row in merged if row["external_urls"]),
        "rows_with_hashtags": sum(1 for row in merged if row["hashtags"]),
        "rows_with_source_url": sum(1 for row in merged if row["source_url"]),
        **merge_stats,
    }
    return stats


def main() -> None:
    """Run the proposal export pipeline from the command line.

    Input: command-line arguments for the snapshot input and output JSONL file.
    Output: writes the normalized dataset to disk and prints a summary of export counts.
    """
    parser = argparse.ArgumentParser(description="Export normalized TextData proposal data as JSONL.")
    parser.add_argument("--input", default="data/cs410_snapshot.json", help="Input snapshot JSON")
    parser.add_argument("--output", default="data/processed/proposals.jsonl", help="Output JSONL path")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    stats = export_jsonl(input_path, output_path)
    print(f"Exported {stats['exported_rows']} records to {output_path}")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
