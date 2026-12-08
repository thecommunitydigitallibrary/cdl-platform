"""Tests for field-weighted BM25 (app.ir.bm25f)."""

import pytest

from app.ir.bm25 import BM25Index
from app.ir.bm25f import BM25FIndex, proposal_fields
from app.ir.rm3 import RM3Config, rm3_search


def fields(title="", hashtags="", description=""):
    return {"title": title.split(), "hashtags": hashtags.split(), "description": description.split()}


DOCS = {
    "title_hit": fields("topic models for reviews", "mining", "we study customer feedback over time"),
    "tag_hit": fields("customer review mining", "topic", "we study customer feedback over time"),
    "desc_hit": fields("customer review mining", "mining", "we fit a topic model to customer feedback"),
    "no_hit": fields("music retrieval", "music", "classical repertoire search by description"),
}


def test_title_beats_hashtags_beats_description():
    index = BM25FIndex(DOCS)
    ranking = [doc for doc, _ in index.search(["topic"], k=None)]
    assert ranking == ["title_hit", "tag_hit", "desc_hit"]


def test_no_match_returns_nothing():
    assert BM25FIndex(DOCS).search(["quantum"]) == []


def test_equal_weights_on_one_field_match_plain_bm25_order():
    docs = {d: {"title": [], "hashtags": [], "description": f["title"] + f["description"]} for d, f in DOCS.items()}
    bm25f = BM25FIndex(docs, b={"description": 0.75})
    bm25 = BM25Index({d: f["description"] for d, f in docs.items()})
    query = ["customer", "feedback", "topic"]
    assert [d for d, _ in bm25f.search(query, k=None)] == [d for d, _ in bm25.search(query, k=None)]


def test_repeating_a_term_saturates():
    index = BM25FIndex({"a": fields(description="topic " * 50), "b": fields(description="topic model")})
    scores = dict(index.search(["topic"], k=None))
    assert scores["a"] < 2.5 * scores["b"]


def test_weighted_query_and_k():
    index = BM25FIndex(DOCS)
    assert len(index.search({"customer": 1.0, "topic": 0.5}, k=2)) == 2


def test_rm3_runs_on_bm25f():
    index = BM25FIndex(DOCS)
    result = rm3_search(index, ["topic"], k=3, config=RM3Config(fb_docs=2, fb_terms=3, min_df=1, max_df_ratio=1.0))
    assert result.results and result.results[0][0] in DOCS


def test_matched_fields_reports_where_terms_hit():
    index = BM25FIndex(DOCS)
    assert index.matched_fields("tag_hit", ["topic", "customer"]) == {"title": ["customer"], "hashtags": ["topic"], "description": ["customer"]}


def test_proposal_fields_splits_hyphenated_hashtags():
    record = {"title": "Query Expansion", "hashtags": ["information-retrieval", "rm3"], "description_clean": "We expand queries."}
    out = proposal_fields(record, stopwords={"we"})
    assert out["title"] == ["query", "expansion"]
    assert out["hashtags"] == ["information", "retrieval", "rm3"]
    assert out["description"] == ["expand", "queries"]


def test_from_records_builds_an_index():
    records = {"1": {"title": "RM3 query expansion", "hashtags": ["rm3"], "description_clean": "pseudo relevance feedback"}}
    index = BM25FIndex.from_records(records)
    assert index.num_docs == 1 and index.search(["rm3"])[0][0] == "1"


def test_zero_weight_drops_a_field():
    index = BM25FIndex(DOCS, weights={"description": 0.0})
    assert "desc_hit" not in dict(index.search(["topic"], k=None))
