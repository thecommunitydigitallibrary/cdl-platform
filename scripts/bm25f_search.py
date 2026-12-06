"""Compare plain BM25 with field-weighted BM25F (title > hashtags > description) on the proposals.

Usage:
    python3 scripts/bm25f_search.py "topic model"
    python3 scripts/bm25f_search.py "relevance feedback" --rm3
    python3 scripts/bm25f_search.py "Rocchio" --concepts
    python3 scripts/bm25f_search.py "topic model" --title-weight 4 --hashtag-weight 2 --description-weight 1
"""

from pathlib import Path
import argparse
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.ir import BM25FIndex, BM25Index, RM3Config, load_corpus, load_stopwords, query_concepts, rm3_search, tokenize  # noqa: E402
from app.ir.concept_search import TEMPLATE_TERMS  # noqa: E402

TAGGED = REPO_ROOT / "data/processed/proposals_tagged.jsonl"
PLAIN = REPO_ROOT / "data/processed/proposals_preprocessed.jsonl"


def show(title, ranked, records, baseline=None):
    print(title)
    for rank, (doc_id, score) in enumerate(ranked, 1):
        mark = "+" if baseline is not None and doc_id not in baseline else " "
        print("%2d. %s %7.3f  %s" % (rank, mark, score, (records[doc_id].get("title") or "")[:90]))
    print()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("query")
    parser.add_argument("--corpus", default=str(TAGGED if TAGGED.exists() else PLAIN))
    parser.add_argument("-k", type=int, default=10)
    parser.add_argument("--title-weight", type=float, default=3.0)
    parser.add_argument("--hashtag-weight", type=float, default=2.0)
    parser.add_argument("--description-weight", type=float, default=1.0)
    parser.add_argument("--tag-weight", type=float, default=1.5)
    parser.add_argument("--concepts", action="store_true", help="also show BM25F with CS410 concept matching")
    parser.add_argument("--rm3", action="store_true", help="also show BM25F + RM3")
    args = parser.parse_args()

    stopwords = load_stopwords()
    docs, records = load_corpus(args.corpus)
    terms = tokenize(args.query, stopwords)
    print("Query terms: %s\n" % " ".join(terms))

    bm25 = BM25Index(docs).search(terms, args.k)
    weights = {"title": args.title_weight, "hashtags": args.hashtag_weight, "tags": args.tag_weight,
               "description": args.description_weight}
    bm25f_index = BM25FIndex.from_records(records, stopwords, weights=weights)
    bm25f = bm25f_index.search(terms, args.k)
    query_terms = terms

    baseline = {doc_id for doc_id, _ in bm25}
    show("BM25 (title + description as one field)", bm25, records)
    show("BM25F (title x%g, hashtags x%g, description x%g)" % (args.title_weight, args.hashtag_weight,
                                                               args.description_weight), bm25f, records, baseline)
    if args.concepts:
        n = bm25f_index.num_docs or 1
        concepts = query_concepts(terms, doc_freq_ratio=lambda t: bm25f_index.doc_freq(t) / n)
        print("Concepts: %s\n" % (", ".join(concepts) or "(none)"))
        query_terms = terms + concepts
        show("BM25F + concepts (concept tags x%g)" % args.tag_weight, bm25f_index.search(query_terms, args.k),
             records, baseline)
    if args.rm3:
        result = rm3_search(bm25f_index, query_terms, k=args.k, config=RM3Config(exclude_terms=TEMPLATE_TERMS))
        print("Expansion terms: " + ", ".join("%s (%.3f)" % (t, w) for t, w in result.expansion_terms) + "\n")
        show("BM25F%s + RM3" % (" + concepts" if args.concepts else ""), result.results, records, baseline)
    print("+ = not in the BM25 top %d" % args.k)


if __name__ == "__main__":
    main()
