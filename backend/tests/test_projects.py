"""Progress reports merged into their project are searchable, offline and live (search_body, consolidate)."""

from app.ir import live_corpus
from app.ir.bm25f import BM25FIndex, search_body

PROPOSAL = {"submission_id": "p1", "title": "Course Search", "description_clean": "We rank lecture videos.",
            "hashtags": ["search"]}
REPORT = {"submission_id": "r1", "title": "Progress Report", "description_clean": "We added Rocchio feedback."}
REPEAT = {"submission_id": "r2", "title": "Progress Report", "description_clean": "We added Rocchio feedback.",
          "duplicate_of": "r1"}
ALREADY = {"submission_id": "r3", "title": "Report", "description_clean": "Old text.",
           "text_already_in_canonical": True}


def test_search_body_adds_report_text_once_and_never_the_title():
    record = dict(PROPOSAL, progress_reports=[REPORT, REPEAT, ALREADY])
    assert search_body(record) == "We rank lecture videos. We added Rocchio feedback."
    assert search_body(PROPOSAL) == "We rank lecture videos."
    assert search_body(dict(PROPOSAL, project_body="from the exporter")) == "from the exporter"


def test_report_text_is_searchable_through_its_project():
    other = {"submission_id": "p2", "title": "Music", "description_clean": "Songs from text."}
    index = BM25FIndex.from_records({"p1": dict(PROPOSAL, progress_reports=[REPORT]), "p2": other})
    assert [doc for doc, _ in index.search(["rocchio"])] == ["p1"]


def _doc(sid, title, description, time):
    return {"_id": sid, "explanation": title, "highlighted_text": description, "source_url": "", "time": time}


def _enrichment():
    project = dict(PROPOSAL, tag_details=[], progress_reports=[REPORT], duplicate_submission_ids=["p1-copy"])
    return live_corpus.OfflineEnrichment([project])


def test_live_reports_fold_into_their_project_by_id():
    docs = [_doc("p1", PROPOSAL["title"], PROPOSAL["description_clean"], 1.0),
            _doc("r1", REPORT["title"], REPORT["description_clean"] + " #rocchio", 2.0),
            _doc("p1-copy", "Course Search (resubmitted)", "We rank lecture videos!", 3.0),
            _doc("p2", "Music", "Songs from text.", 1.5)]
    records, _ = live_corpus.build_records(docs, _enrichment())
    assert sorted(records) == ["p1", "p2"]
    project = records["p1"]
    assert project["source_submission_ids"] == ["p1", "r1"]
    assert project["duplicate_submission_ids"] == ["p1-copy"]
    assert "rocchio" in project["hashtags"]
    assert "Rocchio feedback" in search_body(project)


def test_live_reports_fold_by_content_when_ids_differ():
    # A local copy of TextData gives every submission a new id.
    docs = [_doc("new-p1", PROPOSAL["title"], PROPOSAL["description_clean"], 1.0),
            _doc("new-r1", REPORT["title"], REPORT["description_clean"], 2.0)]
    records, _ = live_corpus.build_records(docs, _enrichment())
    assert list(records) == ["new-p1"]
    assert [r["submission_id"] for r in records["new-p1"]["progress_reports"]] == ["new-r1"]


def test_report_stays_on_its_own_when_its_proposal_is_not_live():
    docs = [_doc("r1", REPORT["title"], REPORT["description_clean"], 2.0)]
    records, _ = live_corpus.build_records(docs, _enrichment())
    assert list(records) == ["r1"]
