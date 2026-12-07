"""Tests for the proposal export and preprocessing pipeline."""

import json

from scripts.export_proposals import (
    build_project_text,
    export_jsonl,
    merge_progress_reports,
    normalize_submission,
    normalize_whitespace,
)
from scripts.preprocess_proposals import build_processed_record


def make_record(
    submission_id: str,
    title: str,
    description: str = "",
    *,
    time: int = 1,
    source_url: str = "",
) -> dict:
    return normalize_submission(
        {
            "submission_id": submission_id,
            "title": title,
            "description": description,
            "time": time,
            "source_url": source_url,
            "submission_url": f"https://textdata.org/submissions/{submission_id}",
            "type": "submission",
        },
        community_id="community",
    )


def make_raw_record(submission_id: str, title: str, description: str = "") -> dict:
    return {
        "submission_id": submission_id,
        "title": title,
        "description": description,
        "time": 1,
        "type": "submission",
    }


def test_project_text_combines_distinct_report_bodies_in_time_order():
    canonical = {"title": "Project title", "description_clean": "Proposal text"}
    reports = [
        {"submission_id": "later", "time": 20, "description_clean": "Second update"},
        {"submission_id": "duplicate", "time": 30, "description_clean": "First update"},
        {"submission_id": "earlier", "time": 10, "description_clean": "First update"},
    ]

    assert build_project_text(canonical, reports) == (
        "Project title Proposal text First update Second update"
    )


def test_export_merges_reports_and_preserves_metadata_and_provenance():
    proposal_id = "6acc71cba8567d79c2f73b8e"
    primary_report_id = "6b03d38705a9aea9650a642c"
    duplicate_report_id = "6b03d06205a9aea9650a62f1"
    proposal = make_record(
        proposal_id,
        "News-Aware",
        "Proposal body #proposal https://textdata.org/project/1",
        time=10,
        source_url="https://proposal.example/project",
    )
    primary_report = make_record(
        primary_report_id,
        "Progress report",
        "Implemented forecast evaluation #rm3 https://reports.example/progress",
        time=30,
        source_url="https://report.example/primary",
    )
    duplicate_report = make_record(
        duplicate_report_id,
        "Duplicate progress report",
        "Implemented forecast evaluation #rm3 https://reports.example/progress",
        time=20,
        source_url="https://report.example/duplicate",
    )
    proposal["hashtags"].append("metadata-only")

    exported, stats = merge_progress_reports([proposal, primary_report, duplicate_report])

    assert [row["submission_id"] for row in exported] == [proposal_id]
    merged = exported[0]
    assert merged["title"] == proposal["title"]
    assert merged["description_raw"] == proposal["description_raw"]
    assert merged["description_clean"] == proposal["description_clean"]
    assert merged["submission_url"] == proposal["submission_url"]
    assert merged["source_url"] == proposal["source_url"]
    assert merged["source_submission_ids"] == [
        proposal_id,
        duplicate_report_id,
        primary_report_id,
    ]
    assert merged["progress_reports"][0]["duplicate_of"] == primary_report_id
    assert merged["progress_reports"][1]["submission_id"] == primary_report_id
    assert merged["project_text"].count("Implemented forecast evaluation") == 1
    assert merged["project_text"].count("rm3") == 1
    assert "metadata-only" not in merged["project_text"]
    assert "https://" not in merged["project_text"]
    assert merged["hashtags"] == ["metadata-only", "proposal", "rm3"]
    assert merged["progress_reports"][0]["source"] == "textdata"
    assert merged["progress_reports"][0]["community_id"] == "community"
    assert merged["progress_reports"][0]["submission_url"].endswith(duplicate_report_id)
    assert merged["progress_reports"][0]["source_url"] == "https://report.example/duplicate"
    assert merged["external_urls"] == [
        "https://proposal.example/project",
        "https://report.example/duplicate",
        "https://report.example/primary",
        "https://reports.example/progress",
    ]
    assert merged["internal_urls"] == ["https://textdata.org/project/1"]
    assert merged["raw_text_for_indexing"] == normalize_whitespace(" ".join([
        merged["project_text"],
        *merged["internal_urls"],
        *merged["external_urls"],
    ]))
    assert "https://report.example/primary" in merged["raw_text_for_indexing"]
    assert stats["matched_report_rows"] == 2
    assert stats["merged_project_rows"] == 1
    assert stats["duplicate_report_rows"] == 1


def test_qft_report_is_preserved_but_not_appended_twice():
    canonical_id = "6ac2fc1ca8567d79c2f6d8a3"
    report_id = "6b0482b105a9aea9650a65e8"
    canonical = make_record(
        canonical_id,
        "QFT-RAG final project",
        "Complete canonical project and progress description",
        source_url="https://canonical.example/qft",
    )
    report = make_record(
        report_id,
        "QFT-RAG progress report",
        "A report body already represented in the canonical text",
        source_url="https://report.example/qft",
    )

    exported, stats = merge_progress_reports([canonical, report])

    assert [row["submission_id"] for row in exported] == [canonical_id]
    merged = exported[0]
    assert merged["source_submission_ids"] == [canonical_id, report_id]
    assert merged["project_text"] == (
        "QFT-RAG final project Complete canonical project and progress description"
    )
    assert merged["progress_reports"][0]["text_already_in_canonical"] is True
    assert merged["progress_reports"][0]["description_raw"] == report["description_raw"]
    assert "A report body already represented" not in merged["project_text"]
    assert "https://report.example/qft" in merged["raw_text_for_indexing"]
    assert "A report body already represented" not in merged["raw_text_for_indexing"]
    assert merged["raw_text_for_indexing"] == normalize_whitespace(" ".join([
        merged["project_text"],
        *merged["internal_urls"],
        *merged["external_urls"],
    ]))
    assert stats["report_text_already_in_canonical_rows"] == 1


def test_duplicate_proposal_is_provenance_not_a_corpus_document():
    canonical_id = "6acc548ea8567d79c2f73693"
    duplicate_id = "6acc58afa8567d79c2f737fd"
    report_id = "6b03697605a9aea9650a5355"
    rows = [
        make_record(canonical_id, "HeartWatch", "Proposal"),
        make_record(duplicate_id, "HeartWatch duplicate", "Duplicate proposal"),
        make_record(report_id, "Progress report", "Report"),
    ]

    exported, stats = merge_progress_reports(rows)

    assert [row["submission_id"] for row in exported] == [canonical_id]
    assert exported[0]["duplicate_submission_ids"] == [duplicate_id]
    assert duplicate_id not in {row["submission_id"] for row in exported}
    assert stats["duplicate_submission_rows"] == 1


def test_export_writes_only_canonical_documents_and_keeps_unresolved_records(tmp_path):
    crypto_id = "6acad4d0a8567d79c2f71089"
    crypto_report_id = "6b13adad05a9aea9650a7bee"
    heartwatch_id = "6acc548ea8567d79c2f73693"
    heartwatch_duplicate_id = "6acc58afa8567d79c2f737fd"
    heartwatch_report_id = "6b03697605a9aea9650a5355"
    ambiguous_id = "6b132f5805a9aea9650a79bf"
    combined_id = "6b03ae0405a9aea9650a5d95"
    pitch_id = "6aaaef54a8567d79c2f64ae6"
    rows = [
        make_raw_record(crypto_id, "CryptoLens", "Proposal"),
        make_raw_record(crypto_report_id, "CryptoLens progress", "Progress"),
        make_raw_record(heartwatch_id, "HeartWatch", "Proposal"),
        make_raw_record(heartwatch_duplicate_id, "HeartWatch duplicate", "Duplicate"),
        make_raw_record(heartwatch_report_id, "HeartWatch progress", "Report"),
        make_raw_record(ambiguous_id, "Data Scout", "Unresolved"),
        make_raw_record(combined_id, "ChainFinder combined", "Combined"),
        make_raw_record(pitch_id, "Project pitch", "Pitch"),
    ]
    input_path = tmp_path / "snapshot.json"
    output_path = tmp_path / "proposals.jsonl"
    input_path.write_text(
        json.dumps({"community_id": "community", "data": rows}),
        encoding="utf-8",
    )

    stats = export_jsonl(input_path, output_path)
    exported = [
        json.loads(line)
        for line in output_path.read_text(encoding="utf-8").splitlines()
    ]
    exported_ids = {row["submission_id"] for row in exported}

    assert stats["total_rows"] == 8
    assert stats["exported_rows"] == 5
    assert stats["rows_removed"] == 3
    assert stats["matched_report_rows"] == 2
    assert stats["merged_project_rows"] == 2
    assert stats["duplicate_rows"] == 1
    assert crypto_report_id not in exported_ids
    assert heartwatch_report_id not in exported_ids
    assert heartwatch_duplicate_id not in exported_ids
    assert {crypto_id, heartwatch_id, ambiguous_id, combined_id, pitch_id} == exported_ids

    ambiguous_export = next(row for row in exported if row["submission_id"] == ambiguous_id)
    assert ambiguous_export == normalize_submission(rows[5], community_id="community")


def test_missing_canonical_keeps_report_as_unmatched_standalone_record():
    report = make_record(
        "6b13adad05a9aea9650a7bee",
        "Project Progress Report - CryptoLens",
        "Progress body",
    )

    exported, stats = merge_progress_reports([report])

    assert exported == [report]
    assert stats["unmatched_report_rows"] == 1
    assert stats["unmatched_report_ids"] == [report["submission_id"]]


def test_missing_report_does_not_change_canonical_record():
    proposal = make_record(
        "6acad4d0a8567d79c2f71089",
        "CryptoLens",
        "Proposal body",
    )

    exported, stats = merge_progress_reports([proposal])

    assert exported == [proposal]
    assert "project_text" not in exported[0]
    assert stats["missing_report_ids"] == ["6b13adad05a9aea9650a7bee"]


def test_empty_report_is_preserved_without_adding_blank_project_text():
    proposal_id = "6acc400da8567d79c2f72e85"
    report_id = "6b04969c05a9aea9650a6639"
    proposal = make_record(proposal_id, "StudySync", "Proposal body")
    report = make_record(report_id, "StudySync progress report", "")

    exported, stats = merge_progress_reports([proposal, report])

    assert [row["submission_id"] for row in exported] == [proposal_id]
    assert exported[0]["project_text"] == "StudySync Proposal body"
    assert exported[0]["source_submission_ids"] == [proposal_id, report_id]
    assert exported[0]["progress_reports"][0]["description_clean"] == ""
    assert stats["matched_report_rows"] == 1


def test_combined_and_ambiguous_records_remain_unchanged():
    combined = make_record(
        "6b03ae0405a9aea9650a5d95",
        "ChainFinder: project proposal and progress report",
        "Combined project text",
    )
    ambiguous = make_record(
        "6b132f5805a9aea9650a79bf",
        "Data Scout: Data Exploration Through Search Project Proposal and Progress Report",
        "Unresolved project text",
    )

    exported, stats = merge_progress_reports([combined, ambiguous])

    assert exported == [combined, ambiguous]
    assert "source_submission_ids" not in exported[0]
    assert stats["ambiguous_rows"] == 1
    assert stats["ambiguous_records"] == [
        {"submission_id": ambiguous["submission_id"], "title": ambiguous["title"]}
    ]


def test_preprocessor_prefers_project_text_without_clean_text_or_metadata():
    record = {
        "title": "proposal title",
        "description_clean": "proposal-only body",
        "clean_text": "wrong clean text",
        "project_text": "merged project body",
        "hashtags": ["metadata-only"],
    }

    processed = build_processed_record(record, set())

    assert processed["tokens"] == ["merged", "project", "body"]
    assert "wrong" not in processed["tokens"]
    assert "metadata-only" not in processed["tokens"]


def test_preprocessor_falls_back_to_title_and_description_when_project_text_missing():
    processed = build_processed_record(
        {"title": "proposal title", "description_clean": "proposal body"},
        set(),
    )

    assert processed["tokens"] == ["proposal", "title", "proposal", "body"]
