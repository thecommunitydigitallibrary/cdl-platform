"""Tests for the concept-match search service (app.ir.concept_search)."""

import json

import pytest

from app.ir.concept_search import ConceptSearch, DataNotReady

PROPOSALS = [
    {"submission_id": "a", "title": "Topic Modeling of Course Reviews", "hashtags": ["lda"],
     "description_clean": "We run LDA topic models over student course reviews.",
     "submission_url": "https://textdata.org/a",
     "tag_details": [{"tag": "topic-modeling", "score": 1.9}, {"tag": "rag", "score": 1.0},
                     {"tag": "dense-retrieval", "score": 0.01}]},
    {"submission_id": "b", "title": "Query Expansion with RM3", "hashtags": ["relevance-feedback"],
     "description_clean": "Pseudo relevance feedback expands queries; we compare against a topic baseline.",
     "submission_url": "https://textdata.org/b",
     "tag_details": [{"tag": "relevance-feedback", "score": 2.0}]},
    {"submission_id": "c", "title": "Music Repertoire Search", "hashtags": ["music"],
     "description_clean": "Find classical pieces from text descriptions.",
     "submission_url": "https://textdata.org/c",
     "tag_details": [{"tag": "semantic-search", "score": 1.6}]},
    {"submission_id": "d", "title": "LDA Topic Tags for Proposals", "hashtags": ["lda", "topic-modeling"],
     "description_clean": "Tag proposals with topics.",
     "tag_details": [{"tag": "topic-modeling", "score": 1.8}]},
]


@pytest.fixture
def service(tmp_path):
    with (tmp_path / "proposals_tagged.jsonl").open("w") as f:
        for row in PROPOSALS:
            f.write(json.dumps(row) + "\n")
    with (tmp_path / "proposal_related_resources.jsonl").open("w") as f:
        f.write(json.dumps({"submission_id": "a", "related_resources": [
            {"url": "https://example.com/lda", "title": "LDA explained", "score": 0.4},
            {"url": "https://example.com/weak", "title": "Weak link", "score": 0.12}]}) + "\n")
    return ConceptSearch(tmp_path, stopwords_path=tmp_path / "none.txt")


def test_title_match_ranks_first_and_explains_the_match(service):
    out = service.search("topic")
    assert [r["submission_id"] for r in out["results"]][:2] in (["a", "d"], ["d", "a"])
    first = out["results"][0]
    assert "title" in first["matched_fields"]


def test_results_carry_tags_and_resources(service):
    top = {r["submission_id"]: r for r in service.search("topic reviews")["results"]}
    assert top["a"]["concept_tags"] == ["topic-modeling"]          # 1.0 (one keyword) and 0.01 filler hidden
    assert [r["title"] for r in top["a"]["related_resources"]] == ["LDA explained"]   # 0.12 link dropped
    assert top["a"]["related_resources"][0]["title"] == "LDA explained"
    assert top["a"]["url"] == "https://textdata.org/a"


def test_tag_filter(service):
    ids = [r["submission_id"] for r in service.search("topic", tag="relevance-feedback")["results"]]
    assert ids == ["b"]


def test_rm3_returns_expansion_terms(service):
    out = service.search("topic", use_rm3=True)
    assert out["results"]
    assert isinstance(out["expansion_terms"], list)


def test_empty_query(service):
    assert service.search("   ")["results"] == []


def test_similar_excludes_itself_and_finds_same_concept(service):
    out = service.similar("a", k=2)
    ids = [r["submission_id"] for r in out["results"]]
    assert "a" not in ids and ids[0] == "d"


def test_similar_unknown_id(service):
    with pytest.raises(KeyError):
        service.similar("zzz")


def test_tag_counts(service):
    assert service.tags()[0] == {"tag": "topic-modeling", "count": 2}


def test_query_maps_to_concept_and_finds_tagged_proposal(service):
    out = service.search("relevance feedback")
    assert "relevance-feedback" in out["concepts"]
    assert out["results"][0]["submission_id"] == "b"
    assert "tags" in out["results"][0]["matched_fields"]


def test_concepts_can_be_turned_off(service):
    assert service.search("relevance feedback", use_concepts=False)["concepts"] == []


def test_missing_data_raises(tmp_path):
    with pytest.raises(DataNotReady):
        ConceptSearch(tmp_path)


def test_weak_tags_still_help_ranking_but_are_not_shown(service):
    # "a" has rag at 1.0: below the display bar, still in the tags field the ranker searches.
    assert "rag" in service.index.doc_term_counts("a")
    assert all(t["tag"] != "rag" for t in service.tags())


def test_stemming_matches_other_word_forms(tmp_path):
    with (tmp_path / "proposals_tagged.jsonl").open("w") as f:
        f.write(json.dumps({"submission_id": "x", "title": "Modeling Topics in Reviews", "hashtags": [],
                            "description_clean": "We model topics."}) + "\n")
    plain = ConceptSearch(tmp_path, stopwords_path=tmp_path / "none.txt", stemmed=False)
    stemmed = ConceptSearch(tmp_path, stopwords_path=tmp_path / "none.txt", stemmed=True)
    assert not plain.search("topic models review", use_concepts=False)["results"]
    assert stemmed.search("topic models review", use_concepts=False)["results"][0]["matched_fields"]["title"]
