"""Tests for concept tags in search (app.ir.concepts) and the BM25F tags field."""

from app.ir.bm25f import BM25FIndex, proposal_fields
from app.ir.concepts import load_taxonomy, query_concepts, record_concepts

TAXONOMY = {
    "relevance-feedback": frozenset({"relevance", "feedback", "rocchio", "prf"}),
    "topic-modeling": frozenset({"topic", "topics", "lda", "modeling", "latent"}),
    "query-expansion": frozenset({"query", "expansion", "rm3"}),
    "tf-idf-test": frozenset({"tf-idf"}),
}


def common(term):
    return 0.5          # every anchor looks common


def rare(term):
    return 0.01         # every anchor looks rare


def test_naming_the_concept_maps_to_it():
    assert query_concepts(["relevance", "feedback"], TAXONOMY, common) == ["relevance-feedback"]


def test_one_rare_anchor_is_enough():
    assert query_concepts(["rocchio"], TAXONOMY, rare) == ["relevance-feedback"]


def test_one_common_anchor_is_not():
    assert query_concepts(["query"], TAXONOMY, common) == []


def test_two_anchors_with_light_stemming():
    assert query_concepts(["topic", "model"], TAXONOMY, common) == ["topic-modeling"]


def test_hyphenated_anchor_matches_split_or_joined_query():
    assert query_concepts(["tf", "idf"], TAXONOMY, rare) == ["tf-idf-test"]
    assert query_concepts(["tfidf"], TAXONOMY, rare) == ["tf-idf-test"]


def test_empty_query():
    assert query_concepts([], TAXONOMY, rare) == []


def test_real_taxonomy_loads_without_tomotopy():
    taxonomy = load_taxonomy()
    assert "relevance-feedback" in taxonomy and "rocchio" in taxonomy["relevance-feedback"]


def test_record_concepts_drops_filler_tags():
    record = {"tag_details": [{"tag": "rag", "score": 2.0}, {"tag": "bm25", "score": 0.01}]}
    assert record_concepts(record) == ["rag"]
    assert record_concepts({"inferred_concept_tags": ["bm25"]}) == ["bm25"]


def test_tags_field_finds_a_proposal_that_never_uses_the_query_words():
    records = {
        "rocchio": {"title": "Rocchio for Note Search", "description_clean": "We apply Rocchio to notes.",
                    "tag_details": [{"tag": "relevance-feedback", "score": 1.0}]},
        "prf": {"title": "Pseudo Feedback for Course Search", "description_clean": "Expand student queries.",
                "tag_details": [{"tag": "relevance-feedback", "score": 1.0}]},
        "music": {"title": "Music Search", "description_clean": "Find songs.",
                  "tag_details": [{"tag": "semantic-search", "score": 1.0}]},
    }
    assert proposal_fields(records["prf"])["tags"] == ["relevance-feedback"]
    with_tags = dict(BM25FIndex.from_records(records).search(["rocchio", "relevance-feedback"], k=None))
    plain = dict(BM25FIndex.from_records(records, weights={"tags": 0}).search(["rocchio", "relevance-feedback"], k=None))
    assert "prf" in with_tags and "prf" not in plain
    assert with_tags["rocchio"] > with_tags["prf"]
    assert "music" not in with_tags


def test_evaluation_metrics_needs_the_title_or_a_hashtag():
    from app.ir.concepts import display_concepts
    details = [{"tag": "evaluation-metrics", "score": 3.0}, {"tag": "rag", "score": 2.0}]
    body_only = {"title": "Course Q&A Assistant", "hashtags": [], "tag_details": details}
    titled = {"title": "Comparing nDCG and MRR for Ranking", "hashtags": [], "tag_details": details}
    assert display_concepts(body_only) == ["rag"]
    assert display_concepts(titled) == ["evaluation-metrics", "rag"]
