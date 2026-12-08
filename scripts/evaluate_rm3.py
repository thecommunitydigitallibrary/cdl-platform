#!/usr/bin/env python3
"""Evaluate the team's search systems on a labeled query set.

Systems compared:
    BM25            unigram BM25 over title + description (the proposal's baseline)
    BM25+RM3        BM25 with RM3 query expansion
    BM25F           field-weighted BM25: title > hashtags > description
    BM25F+C         BM25F with CS410 concept matching (query -> concept tags, tags as a field)
    BM25F+C+RM3     BM25F+C with RM3 query expansion
    ... stem        BM25 and BM25F+C+RM3 again, with light stemming
    --run FILE      any other system's saved top results, e.g. TextData's own search
                    (scripts/textdata_search_run.py writes one)

Two steps:

1. Build a judging pool (the union of every system's top results), so each system's new
   documents get labeled instead of being counted as non-relevant:

       python3 scripts/evaluate_rm3.py pool --queries eval/queries.tsv --output data/eval/pool.tsv

2. After the team fills in the ``relevance`` column, score every system:

       python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv

File formats (tab-separated, with a header row):
    queries:  query_id, query
    qrels:    query_id, doc_id, relevance   (0 = not relevant, 1 = relevant, 2 = highly relevant;
              extra columns are ignored)
"""

import argparse
import csv
import dataclasses
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from app.ir import BM25FIndex, BM25Index, load_corpus, load_stopwords, query_concepts, rm3_search, tokenize  # noqa: E402
from app.ir.tokenizer import stem  # noqa: E402
from app.ir.concept_search import TEMPLATE_TERMS  # noqa: E402
from app.ir.metrics import average_precision, ndcg_at_k, precision_at_k  # noqa: E402
from rm3_search import add_rm3_arguments, config_from_args  # noqa: E402

SYSTEMS = ["BM25", "BM25+RM3", "BM25F", "BM25F+C", "BM25F+C+RM3", "BM25 stem", "BM25F+C+RM3 stem"]
SNIPPET_CHARS = 200


def read_tsv(path):
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def read_qrels(path):
    """Return ({query_id: {doc_id: grade}}, number of rows left unlabeled)."""
    qrels, unlabeled = {}, 0
    for row in read_tsv(path):
        grade = (row.get("relevance") or "").strip()
        if not grade:
            unlabeled += 1
            continue
        qrels.setdefault(row["query_id"], {})[row["doc_id"]] = int(grade)
    return qrels, unlabeled


def add_concept_tags(records, tags_path):
    """Copy each proposal's LDA concept tags (from train_lda.py's output) into its record."""
    path = Path(tags_path)
    if not path.exists():
        print("Note: %s not found, so the +C systems run without concept tags." % path)
        return
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if row["submission_id"] in records:
                    records[row["submission_id"]]["tag_details"] = row.get("tag_details") or []


class Systems:
    def __init__(self, docs, records, stopwords, config):
        self.stopwords = stopwords
        self.bm25 = BM25Index(docs)
        self.bm25f = BM25FIndex.from_records(records, stopwords, weights={"tags": 0.0})
        self.bm25f_c = BM25FIndex.from_records(records, stopwords)
        # The same baseline and full system with light stemming (app/ir/tokenizer.stem).
        self.bm25_s = BM25Index({d: [stem(t) for t in tokens] for d, tokens in docs.items()})
        self.bm25f_c_s = BM25FIndex.from_records(records, stopwords, stemmed=True)
        self.config = config
        # Template hashtags (fa2026, techreview, ...) are indexed in BM25F; keep them out of expansions.
        self.config_f = dataclasses.replace(config, exclude_terms=config.exclude_terms | TEMPLATE_TERMS)

    def concepts(self, terms):
        n = self.bm25f_c.num_docs or 1
        return query_concepts(terms, doc_freq_ratio=lambda t: self.bm25f_c.doc_freq(t) / n)

    def run(self, query):
        """Full rankings (doc ids, best first) for each system."""
        terms = tokenize(query, self.stopwords)
        with_concepts = terms + self.concepts(terms)
        stemmed = [stem(t) for t in terms]
        ids = lambda ranked: [doc_id for doc_id, _ in ranked]  # noqa: E731
        return {
            "BM25": ids(self.bm25.search(terms, None)),
            "BM25+RM3": ids(rm3_search(self.bm25, terms, None, self.config).results),
            "BM25F": ids(self.bm25f.search(terms, None)),
            "BM25F+C": ids(self.bm25f_c.search(with_concepts, None)),
            "BM25F+C+RM3": ids(rm3_search(self.bm25f_c, with_concepts, None, self.config_f).results),
            "BM25 stem": ids(self.bm25_s.search(stemmed, None)),
            "BM25F+C+RM3 stem": ids(rm3_search(self.bm25f_c_s, stemmed + self.concepts(terms), None,
                                               self.config_f).results),
        }


def project_map(records):
    """{submission id: project id} for progress reports and duplicates the exporter merged."""
    parent = {}
    for project_id, record in records.items():
        for sid in (record.get("source_submission_ids") or [])[1:]:
            parent[sid] = project_id
        for sid in record.get("duplicate_submission_ids") or []:
            parent[sid] = project_id
    return parent


def qrels_to_projects(qrels, parent):
    """Judgments on a merged report count for its project when the proposal itself was not judged."""
    projects = {}
    for query_id, judged in qrels.items():
        grades = {doc: grade for doc, grade in judged.items() if doc not in parent}
        for doc, grade in judged.items():
            if doc in parent and parent[doc] not in judged:
                grades[parent[doc]] = max(grade, grades.get(parent[doc], 0))
        projects[query_id] = grades
    return projects


def read_runs(paths, parent=None):
    """{query_id: {system: [doc ids, best first]}} from run files (query_id, system, rank, doc_id).

    With ``parent`` (project_map), a merged report or duplicate counts as its project, listed once.
    """
    parent = parent or {}
    runs = {}
    for path in paths or []:
        for row in read_tsv(path):
            ranked = runs.setdefault(row["query_id"], {}).setdefault(row["system"], [])
            ranked.append((int(row["rank"]), parent.get(row["doc_id"], row["doc_id"])))
    return {q: {name: list(dict.fromkeys(d for _, d in sorted(ranked))) for name, ranked in systems.items()}
            for q, systems in runs.items()}


def all_runs(systems, query, extra):
    runs = systems.run(query["query"])
    runs.update(extra.get(query["query_id"], {}))
    return runs


def snippet(record):
    text = " ".join((record.get("description_clean") or "").split())
    return text if len(text) <= SNIPPET_CHARS else text[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "..."


def command_pool(args, systems, records):
    judged = set()
    if args.new_only:
        with Path(args.new_only).open(encoding="utf-8") as handle:
            judged = {(r["query_id"], r["doc_id"]) for r in csv.DictReader(handle, delimiter="\t")}
    parent = project_map(records)
    judged |= {(query_id, parent[doc]) for query_id, doc in judged if doc in parent}
    rows = []
    extra = read_runs(args.run, parent)
    for query in read_tsv(args.queries):
        runs = all_runs(systems, query, extra)
        pooled = sorted({doc_id for ranking in runs.values() for doc_id in ranking[: args.depth]
                         if (query["query_id"], doc_id) not in judged})
        rows.extend((query["query_id"], doc_id, "", query["query"], records[doc_id].get("title", ""),
                     snippet(records[doc_id]), records[doc_id].get("submission_url", ""))
                    for doc_id in pooled)
    output = Path(args.output)
    if output.exists() and not args.force:
        sys.exit("%s already exists; pass --force to overwrite it (this discards any labels)." % output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["query_id", "doc_id", "relevance", "query", "title", "snippet", "url"])
        writer.writerows(rows)
    queries = len({row[0] for row in rows})
    print("Wrote %d (query, document) pairs for %d queries to %s. Fill in the relevance column "
          "(0 = not relevant, 1 = relevant, 2 = highly relevant)." % (len(rows), queries, output))


def command_eval(args, systems, records):
    parent = project_map(records)
    extra = read_runs(args.run, parent)
    qrels, unlabeled = read_qrels(args.qrels)
    qrels = qrels_to_projects(qrels, parent)
    if unlabeled:
        print("Warning: %d rows in %s have no relevance label and were skipped." % (unlabeled, args.qrels))
    metric_names = ["P@5", "P@%d" % args.k, "MAP", "nDCG@%d" % args.k, "unjudged@%d" % args.k]
    totals, evaluated = {}, 0
    for query in read_tsv(args.queries):
        judgments = qrels.get(query["query_id"])
        if not judgments:
            print("Skipping query %s: no judgments." % query["query_id"])
            continue
        evaluated += 1
        for system, ranking in all_runs(systems, query, extra).items():
            values = [
                precision_at_k(ranking, judgments, 5),
                precision_at_k(ranking, judgments, args.k),
                average_precision(ranking, judgments),
                ndcg_at_k(ranking, judgments, args.k),
                float(sum(1 for doc_id in ranking[: args.k] if doc_id not in judgments)),
            ]
            if args.per_query:
                print("%-6s %-12s %s" % (query["query_id"], system, "  ".join("%.4f" % v for v in values)))
            sums = totals.setdefault(system, [0.0] * len(values))
            for i, value in enumerate(values):
                sums[i] += value
    if not evaluated:
        sys.exit("No queries with judgments; nothing to evaluate.")
    print("\nMean over %d queries" % evaluated)
    print("%-18s " % "system" + "  ".join("%12s" % name for name in metric_names))
    for system in SYSTEMS + sorted(set(totals) - set(SYSTEMS)):
        if system in totals:
            print("%-18s " % system + "  ".join("%12.4f" % (value / evaluated) for value in totals[system]))
    print("\nunjudged@%d is the mean number of top-%d results with no label; they score as "
          "non-relevant, so a high value means that system is being under-credited." % (args.k, args.k))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="command", required=True)

    pool = subparsers.add_parser("pool", help="Write the union of every system's top results for labeling")
    pool.add_argument("--queries", required=True)
    pool.add_argument("--output", required=True)
    pool.add_argument("--depth", type=int, default=10, help="Top results taken from each system")
    pool.add_argument("--force", action="store_true", help="Overwrite an existing output file")
    pool.add_argument("--new-only", metavar="QRELS",
                      help="Only write pairs that are not already in this labeled file (e.g. after adding a system)")

    evaluate = subparsers.add_parser("eval", help="Score every system against judgments")
    evaluate.add_argument("--queries", required=True)
    evaluate.add_argument("--qrels", required=True)
    evaluate.add_argument("-k", type=int, default=10)
    evaluate.add_argument("--per-query", action="store_true")

    for sub in (pool, evaluate):
        add_rm3_arguments(sub)
        sub.add_argument("--run", action="append", metavar="FILE",
                         help="Extra system's results (query_id, system, rank, doc_id); repeatable")
        sub.add_argument("--tags", default=str(REPO_ROOT / "data/processed/proposals_tagged.jsonl"),
                         help="train_lda.py output with each proposal's concept tags")

    args = parser.parse_args()
    stopwords = load_stopwords()
    docs, records = load_corpus(args.corpus)
    add_concept_tags(records, args.tags)
    systems = Systems(docs, records, stopwords, config_from_args(args))
    handler = command_pool if args.command == "pool" else command_eval
    handler(args, systems, records)


if __name__ == "__main__":
    main()
