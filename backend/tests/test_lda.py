"""Tests for tomotopy LDA modeling, coherence evaluation, concept tagging, and CLI scripts."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.lda.coherence import compute_coherence, evaluate_topic_counts
from backend.app.lda.model import LDAModel
from backend.app.lda.tagger import CS410ConceptTagger


def test_tomotopy_lda_train_save_and_edge_cases():
    """Verify tomotopy LDAModel training, topic words, inference, and serialization."""
    sample_docs = [
        ["information", "retrieval", "bm25", "search", "ranking"],
        ["information", "retrieval", "search", "bm25", "engine"],
        ["rocchio", "relevance", "feedback", "query", "expansion"],
        ["rocchio", "algorithm", "relevance", "feedback", "weights"],
    ]

    model = LDAModel(k=2, min_df=1, rm_top=0, seed=42)
    model.add_documents(sample_docs)
    model.train(iterations=30, burn_in=5)

    assert model.k == 2
    assert model.num_vocabs > 0
    assert model.perplexity > 0

    top_words = model.get_topic_words(0, top_n=3)
    assert len(top_words) == 3
    assert isinstance(top_words[0][0], str)
    assert isinstance(top_words[0][1], float)

    # Inference on seen, empty, and out-of-vocab tokens
    inferred = model.infer_topics(["search", "retrieval", "engine"])
    assert len(inferred) == 2
    assert abs(sum(inferred) - 1.0) < 1e-4

    empty_dist = model.infer_topics([])
    assert empty_dist == [0.5, 0.5]

    oov_dist = model.infer_topics(["zzzzcompletelyunknown"])
    assert len(oov_dist) == 2
    assert abs(sum(oov_dist) - 1.0) < 1e-4

    # Save and reload
    with tempfile.TemporaryDirectory() as tmpdir:
        save_path = Path(tmpdir) / "model.bin"
        model.save(save_path)
        loaded = LDAModel.load(save_path)
        assert loaded.k == model.k
        assert len(loaded.get_topic_words(0, top_n=3)) == 3


def test_tomotopy_coherence():
    """Verify built-in tomotopy UMass and NPMI coherence evaluation."""
    sample_docs = [
        ["information", "retrieval", "bm25", "ranking"],
        ["information", "retrieval", "search", "engine"],
        ["rocchio", "relevance", "feedback", "query"],
        ["rocchio", "relevance", "algorithm", "expansion"],
    ]

    model = LDAModel(k=2, min_df=1, rm_top=0, seed=42)
    model.add_documents(sample_docs)
    model.train(iterations=20)

    u_mass = compute_coherence(model.model, metric="u_mass")
    c_npmi = compute_coherence(model.model, metric="c_npmi")
    assert isinstance(u_mass, float)
    assert isinstance(c_npmi, float)

    eval_results = evaluate_topic_counts(sample_docs, k_candidates=[2, 3], iterations=15, min_df=1, rm_top=0)
    assert [r["k"] for r in eval_results] == [2, 3]
    for res in eval_results:
        assert "c_umass" in res
        assert "c_npmi" in res
        assert "perplexity" in res


def test_concept_tagger_rocchio_mismatch():
    """Verify that concept tagger resolves 'Rocchio' to 'relevance-feedback'."""
    sample_docs = [
        ["rocchio", "relevance", "feedback", "query", "expansion", "prf"],
        ["rocchio", "relevance", "weights", "positive", "negative"],
        ["bm25", "okapi", "ranking", "tf-idf", "search"],
        ["bm25", "ranking", "retrieval", "engine"],
    ]

    model = LDAModel(k=2, min_df=1, rm_top=0, seed=42)
    model.add_documents(sample_docs)
    model.train(iterations=30, burn_in=5)

    tagger = CS410ConceptTagger(model=model)
    inferred = tagger.infer_tags(["rocchio", "algorithm", "weights"], top_k=3)
    tag_names = [t["tag"] for t in inferred]

    assert "relevance-feedback" in tag_names


def test_hyphen_and_split_term_matching_no_double_counting():
    """Verify hyphenated, concatenated, and split variants match once without double counting."""
    sample_docs = [
        ["bm25", "okapi", "ranking", "tf-idf", "search"],
        ["bm25", "ranking", "retrieval", "engine"],
    ]

    model = LDAModel(k=2, min_df=1, rm_top=0, seed=42)
    model.add_documents(sample_docs)
    model.train(iterations=20)

    tagger = CS410ConceptTagger(model=model)

    bm25_hyphen = next(t for t in tagger.infer_tags(["tf-idf"], top_k=5) if t["tag"] == "bm25")
    bm25_split = next(t for t in tagger.infer_tags(["tf", "idf"], top_k=5) if t["tag"] == "bm25")
    bm25_concat = next(t for t in tagger.infer_tags(["tfidf"], top_k=5) if t["tag"] == "bm25")

    assert bm25_hyphen["matched_keywords"] == ["tf-idf"]
    assert bm25_split["matched_keywords"] == ["tf-idf"]
    assert bm25_concat["matched_keywords"] == ["tf-idf"]

    kmeans_tags = [t["tag"] for t in tagger.infer_tags(["k", "means", "algorithm"], top_k=3)]
    assert "text-clustering" in kmeans_tags

    hc_tags = tagger.infer_tags(["healthcare"], top_k=3)
    assert hc_tags[0]["tag"] == "healthcare"
    assert "healthcare" in hc_tags[0]["matched_keywords"]


def test_author_hashtag_boost_and_min_score_filtering():
    """Verify min_score filtering drops low-scoring tags and existing hashtags get boosted."""
    filler = [
        "project", "proposal", "team", "system", "method", "study", "paper",
        "table", "figure", "section", "overview", "approach", "workflow",
        "prototype", "interface", "user", "platform", "service", "baseline",
    ]
    sample_docs = [
        ["bm25", "okapi", "ranking", "tf-idf", "search"] + filler,
        ["rocchio", "relevance", "feedback", "query", "expansion"] + filler,
    ]

    model = LDAModel(k=2, min_df=1, rm_top=0, seed=42)
    model.add_documents(sample_docs)
    model.train(iterations=20)

    tagger = CS410ConceptTagger(model=model)

    unfiltered = tagger.infer_tags(["rocchio"], top_k=10, min_score=0.0)
    filtered = tagger.infer_tags(["rocchio"], top_k=10, min_score=0.1)
    assert filtered[0]["tag"] == "relevance-feedback"
    assert all(t["score"] >= 0.1 for t in filtered)
    assert len(filtered) <= len(unfiltered)

    # High min_score excludes pure topic-inferred concepts on OOV text
    assert tagger.infer_tags(["unknownwordxyz"], top_k=5, min_score=0.5) == []

    # Author hashtag boost works in tag_proposal_record
    enriched = tagger.tag_proposal_record(
        {"title": "Note Search", "tokens": ["note", "system"], "hashtags": ["#finance"]},
        top_k=5,
        min_score=0.1,
    )
    assert "finance" in enriched["inferred_concept_tags"]
    assert all(d["score"] >= 0.1 for d in enriched["tag_details"])


def test_train_and_infer_cli_end_to_end():
    """Verify scripts/train_lda.py and scripts/infer_tags.py end-to-end with empty-token handling and min_score."""
    filler = [
        "project", "proposal", "team", "system", "method", "study", "paper",
        "table", "figure", "section", "overview", "approach", "workflow",
        "prototype", "interface", "user", "platform", "service", "baseline",
    ]
    records = [
        {"submission_id": "p1", "title": "Rocchio Retrieval", "hashtags": [], "tokens": ["rocchio", "query", "formulation", "retrieval"] + filler},
        {"submission_id": "p2", "title": "BM25 Ranking", "hashtags": [], "tokens": ["bm25", "okapi", "ranking", "tf-idf", "search"] + filler},
        {"submission_id": "p3", "title": "LDA Topics", "hashtags": [], "tokens": ["lda", "topic", "modeling", "dirichlet", "gibbs"] + filler},
        {"submission_id": "p4", "title": "RAG Assistant", "hashtags": [], "tokens": ["rag", "llm", "generation", "prompting", "context"] + filler},
        {"submission_id": "p5", "title": "Empty Doc", "hashtags": [], "tokens": []},
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        corpus_path = tmp / "proposals_preprocessed.jsonl"
        model_path = tmp / "lda_model.bin"
        tagged_path = tmp / "proposals_tagged.jsonl"

        with corpus_path.open("w", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec) + "\n")

        train_proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "train_lda.py"),
                "--input", str(corpus_path),
                "--output-model", str(model_path),
                "--output-tagged", str(tagged_path),
                "--evaluate-k",
                "--k-candidates", "2,3",
                "--iterations", "15",
                "--burn-in", "5",
                "--min-df", "1",
                "--rm-top", "0",
                "--min-score", "0.1",
            ],
            cwd=str(REPO_ROOT),
            check=True,
            capture_output=True,
            text=True,
        )
        assert "Recommended optimal K:" in train_proc.stdout
        assert model_path.exists()
        assert tagged_path.exists()

        tagged_rows = [json.loads(line) for line in tagged_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        assert len(tagged_rows) == len(records)

        # Empty-token record should not crash and should have no tags
        empty_row = next(r for r in tagged_rows if r["submission_id"] == "p5")
        assert empty_row["inferred_concept_tags"] == []

        # Every saved tag must satisfy min_score=0.1
        for row in tagged_rows:
            assert all(detail["score"] >= 0.1 for detail in row["tag_details"])

        # Test scripts/infer_tags.py --text with default min_score=0.1
        infer_text = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "infer_tags.py"),
                "--model", str(model_path),
                "--text", "rocchio query formulation",
                "--min-score", "0.1",
            ],
            cwd=str(REPO_ROOT),
            check=True,
            capture_output=True,
            text=True,
        )
        assert "relevance-feedback" in infer_text.stdout
        assert "query-expansion" in infer_text.stdout
        for line in infer_text.stdout.splitlines():
            if "|" in line and not line.strip().startswith("Rank"):
                score_val = float(line.split("|")[2].strip())
                assert score_val >= 0.1

        # Test scripts/infer_tags.py --id
        infer_id = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "infer_tags.py"),
                "--model", str(model_path),
                "--corpus", str(corpus_path),
                "--id", "p2",
                "--min-score", "0.1",
            ],
            cwd=str(REPO_ROOT),
            check=True,
            capture_output=True,
            text=True,
        )
        assert "Proposal: BM25 Ranking" in infer_id.stdout
        assert "bm25" in infer_id.stdout


if __name__ == "__main__":
    tests = [
        test_tomotopy_lda_train_save_and_edge_cases,
        test_tomotopy_coherence,
        test_concept_tagger_rocchio_mismatch,
        test_hyphen_and_split_term_matching_no_double_counting,
        test_author_hashtag_boost_and_min_score_filtering,
        test_train_and_infer_cli_end_to_end,
    ]
    print("Running tomotopy LDA tests...")
    for fn in tests:
        fn()
        print(f"  [PASS] {fn.__name__}")
    print("All tests passed!")
