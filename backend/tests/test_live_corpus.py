"""Tests for reading Concept Match proposals from TextData's database (app.ir.live_corpus)."""

import pytest

bson = pytest.importorskip("bson")
mongomock = pytest.importorskip("mongomock")
from bson import ObjectId  # noqa: E402

from app.ir import concept_search, live_corpus  # noqa: E402

CS410 = ObjectId()
OTHER = ObjectId()
USER = str(ObjectId())


def _submission(title, description, communities, deleted=False):
    return {"_id": ObjectId(), "explanation": title, "highlighted_text": description, "source_url": "",
            "communities": communities, "time": 1.0, "deleted": deleted, "type": "submit_context"}


@pytest.fixture
def db():
    database = mongomock.MongoClient().db
    database.communities.insert_one({"_id": CS410, "name": "CS410 Fall 2026 (local)"})
    database.logs.insert_many([
        _submission("Rocchio Feedback for Course Search", "We apply #relevance-feedback with Rocchio.", {USER: [CS410]}),
        _submission("Music Search", "Find songs from text descriptions.", {USER: [CS410]}),
        _submission("Deleted proposal", "Rocchio again.", {USER: [CS410]}, deleted=True),
        _submission("Another community", "Rocchio elsewhere.", {USER: [OTHER]}),
    ])
    return database


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch, tmp_path):
    monkeypatch.setattr(concept_search, "_live", {"instance": None, "fingerprint": None, "checked": 0.0,
                                                  "community": None, "enrichment": None})
    monkeypatch.setattr(concept_search, "REFRESH_SECONDS", 0.0)
    monkeypatch.setenv("CONCEPT_MATCH_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("CONCEPT_MATCH_COMMUNITY_ID", raising=False)


def test_resolves_local_community_by_name(db):
    assert live_corpus.resolve_community_id(db) == str(CS410)


def test_fetch_keeps_only_live_cs410_submissions(db):
    try:
        docs = live_corpus.fetch_submissions(db, str(CS410))
    except NotImplementedError:
        pytest.skip("mongomock lacks an aggregation operator used here")
    assert sorted(d["explanation"] for d in docs) == ["Music Search", "Rocchio Feedback for Course Search"]


def test_record_shape_and_keyword_tags():
    doc = _submission("Rocchio Feedback", "Pseudo relevance feedback with #relevance-feedback and BM25 ranking.", {})
    records, _ = live_corpus.build_records([doc], live_corpus.OfflineEnrichment())
    record = records[str(doc["_id"])]
    assert record["submission_url"] == "/submissions/%s" % doc["_id"]
    assert record["hashtags"] == ["relevance-feedback"]
    assert record["tag_source"] == "keywords"
    assert record["tag_details"][0]["tag"] == "relevance-feedback"   # keywords + hashtag boost


def test_lda_tags_reused_by_content_when_ids_differ():
    doc = _submission("Rocchio Feedback", "Pseudo relevance feedback.", {})
    offline = {"submission_id": "textdata-org-id", "title": "Rocchio Feedback",
               "description_clean": "Pseudo relevance feedback.",
               "tag_details": [{"tag": "query-expansion", "score": 1.2}]}
    enrichment = live_corpus.OfflineEnrichment([offline], {"textdata-org-id": [{"url": "https://x", "title": "X"}]})
    records, resources = live_corpus.build_records([doc], enrichment)
    record = records[str(doc["_id"])]
    assert record["tag_source"] == "lda"
    assert record["tag_details"][0]["tag"] == "query-expansion"
    assert resources[str(doc["_id"])][0]["title"] == "X"


def test_fingerprint_changes_on_edit():
    doc = _submission("Title", "Text", {})
    before = live_corpus.fingerprint([doc])
    doc["highlighted_text"] = "Edited text"
    assert live_corpus.fingerprint([doc]) != before


def test_live_index_picks_up_new_submissions(db, monkeypatch):
    def fetch(database, cid):   # mongomock-independent stand-in for the aggregation
        return [d for d in database.logs.find({"deleted": {"$ne": True}})
                if any(ObjectId(cid) in ids for ids in d["communities"].values())]
    monkeypatch.setattr(live_corpus, "fetch_submissions", fetch)

    service = concept_search.get_concept_search(db)
    assert service.source == "database" and len(service.records) == 2
    assert not service.search("knowledge graph")["results"]

    db.logs.insert_one(_submission("Knowledge Graph Search", "Entity linking over a knowledge graph.", {USER: [CS410]}))
    service = concept_search.get_concept_search(db)
    assert len(service.records) == 3
    top = service.search("knowledge graph")["results"][0]
    assert top["title"] == "Knowledge Graph Search"
    assert "knowledge-graph" in top["concept_tags"]


def test_falls_back_to_files_without_a_cs410_community(monkeypatch, tmp_path):
    empty = mongomock.MongoClient().db
    (tmp_path / "proposals_tagged.jsonl").write_text(
        '{"submission_id": "a", "title": "File proposal", "description_clean": "From the snapshot."}\n')
    monkeypatch.setattr(concept_search, "_file_instance", None)
    service = concept_search.get_concept_search(empty)
    assert service.source == "files" and list(service.records) == ["a"]


def test_new_cs410_submission_is_tagged_and_stored(db):
    doc = _submission("Rocchio Relevance Feedback", "Pseudo relevance feedback with #relevance-feedback.", {USER: [CS410]})
    db.logs.insert_one(doc)
    shown = live_corpus.tag_submission(db, doc["_id"], doc["explanation"], doc["highlighted_text"], str(CS410))
    stored = db.logs.find_one({"_id": doc["_id"]})
    assert shown == stored["concept_tags"] and "relevance-feedback" in shown
    assert all(d["score"] > 0 for d in stored["concept_tag_details"])


def test_other_communities_are_not_tagged(db):
    doc = _submission("Rocchio Relevance Feedback", "Pseudo relevance feedback.", {USER: [OTHER]})
    db.logs.insert_one(doc)
    assert live_corpus.tag_submission(db, doc["_id"], doc["explanation"], doc["highlighted_text"],
                                      doc["communities"]) is None
    assert "concept_tags" not in db.logs.find_one({"_id": doc["_id"]})


def test_stored_tags_are_used_by_the_live_index():
    doc = _submission("Untitled", "Nothing matching here.", {})
    doc["concept_tag_details"] = [{"tag": "rag", "score": 2.0, "matched_keywords": ["rag", "llm"]}]
    records, _ = live_corpus.build_records([doc], live_corpus.OfflineEnrichment())
    assert records[str(doc["_id"])]["tag_details"][0]["tag"] == "rag"
