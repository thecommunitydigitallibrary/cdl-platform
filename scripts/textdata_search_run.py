#!/usr/bin/env python3
"""Save TextData's own search results for the evaluation queries, to compare against Concept Match.

Runs each query in eval/queries.tsv through the running app's regular search (the search bar,
restricted to the CS410 community) and writes its top 10 as a run file for evaluate_rm3.py:

    python3 scripts/textdata_search_run.py                     # writes data/eval/textdata_search_run.tsv
    python3 scripts/evaluate_rm3.py eval --queries eval/queries.tsv --qrels data/eval/pool.tsv \\
        --run data/eval/textdata_search_run.tsv

The local copy has different submission ids from textdata.org, so each result is mapped back to the
snapshot's id by its title (and, for repeated titles, its text). Logs in with the local test account
that scripts/load_snapshot.py creates. Standard library only.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from load_snapshot import LOCAL_PASSWORD, LOCAL_USER, call, login  # noqa: E402

SYSTEM = "TextData search"


def norm(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>|[*#`_\[\]()]", " ", text or "")).strip().lower()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://localhost:8080")
    parser.add_argument("--community", default="CS410 Fall 2026 (local)")
    parser.add_argument("--queries", default=str(REPO_ROOT / "eval/queries.tsv"))
    parser.add_argument("--corpus", default=str(REPO_ROOT / "data/processed/proposals_preprocessed.jsonl"))
    parser.add_argument("--output", default=str(REPO_ROOT / "data/eval/textdata_search_run.tsv"))
    parser.add_argument("-k", type=int, default=10)
    args = parser.parse_args()

    token = login(args.base, LOCAL_USER, LOCAL_PASSWORD)
    if not token:
        sys.exit("Could not log in to %s as %s; run scripts/load_snapshot.py first." % (args.base, LOCAL_USER))
    _, resp = call(args.base, "GET", "communities", token)
    cid = next((c["community_id"] for c in resp.get("community_info", []) if c["name"] == args.community), None)
    if not cid:
        sys.exit("No community named %r on %s." % (args.community, args.base))

    by_title = {}
    with open(args.corpus, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                by_title.setdefault(norm(record.get("title")), []).append(record)

    with open(args.queries, encoding="utf-8") as handle:
        queries = list(csv.DictReader(handle, delimiter="\t"))
    rows, unmapped = [], 0
    for query in queries:
        status, resp = call(args.base, "GET", "search/website", token, params={
            "community": cid, "source": "website_searchbar", "query": query["query"], "page": 0})
        if status != 200:
            sys.exit("Search failed for %r (%s): %s" % (query["query"], status, resp.get("message")))
        taken = set()
        for rank, hit in enumerate(resp.get("search_results_page", [])[: args.k], start=1):
            candidates = [r for r in by_title.get(norm(hit.get("title")), []) if r["submission_id"] not in taken]
            if len(candidates) > 1:     # repeated title: use the highlighted snippet to tell them apart
                pieces = [p for p in norm(hit.get("description")).split(" .... ") if len(p) > 20]
                narrowed = [r for r in candidates if any(
                    p[:60] in norm(r.get("description_raw") or r.get("description_clean")) for p in pieces)]
                candidates = narrowed or candidates
            if not candidates:
                unmapped += 1
                continue
            taken.add(candidates[0]["submission_id"])
            rows.append((query["query_id"], SYSTEM, rank, candidates[0]["submission_id"]))
        print("%s  %d results  %s" % (query["query_id"], resp.get("total_num_results", 0), query["query"]))

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["query_id", "system", "rank", "doc_id"])
        writer.writerows(rows)
    print("Wrote %d results to %s%s" % (len(rows), args.output,
                                        " (%d could not be mapped to the snapshot)" % unmapped if unmapped else ""))


if __name__ == "__main__":
    main()
