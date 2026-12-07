#!/usr/bin/env python3
"""Manual judgments for concept tags and resource links (the proposal's second evaluation).

1. Write two labeling sheets (a fixed random sample, so every run gives the same rows):

     python3 scripts/evaluate_tags_links.py sheets

   data/eval/tags_sheet.tsv   one row per (proposal, concept tag shown in the app)
   data/eval/links_sheet.tsv  one row per (proposal, linked resource shown in the app)

2. Fill in the ``correct`` column with 1 (the tag fits / the resource is relevant to the
   proposal) or 0. Open the proposal link when the title and snippet are not enough.

3. Score them:

     python3 scripts/evaluate_tags_links.py score

   Tags:  precision overall and per tag.
   Links: precision overall, precision@1 (each proposal's top link), and precision by link score.

data/ is gitignored: the sheets quote other students' proposals, so share them privately.
"""

import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
from app.ir.concepts import DISPLAY_TAG_SCORE, record_concepts  # noqa: E402
from app.ir.concept_search import MIN_LINK_SCORE  # noqa: E402

PROCESSED = REPO_ROOT / "data" / "processed"
EVAL_DIR = REPO_ROOT / "data" / "eval"
TAGS_SHEET = EVAL_DIR / "tags_sheet.tsv"
LINKS_SHEET = EVAL_DIR / "links_sheet.tsv"
SNIPPET_CHARS = 300
SHOWN_LINKS = 3          # the app shows each proposal's top 3 related resources


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def snippet(text, n=SNIPPET_CHARS):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "..."


def proposal_url(record):
    return record.get("submission_url") or "https://textdata.org/submissions/%s" % record["submission_id"]


def write_tsv(path, header, rows, force):
    if path.exists() and not force:
        sys.exit("%s already exists; pass --force to overwrite it (this discards any labels)." % path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(header)
        writer.writerows(rows)
    print("Wrote %d rows to %s" % (len(rows), path))


def command_sheets(args):
    records = {r["submission_id"]: r for r in read_jsonl(args.tags)}
    rng = random.Random(args.seed)

    # Tags: sample proposals that have at least one shown tag, then take every shown tag.
    tagged = sorted(sid for sid, r in records.items() if record_concepts(r))
    tag_rows = []
    for sid in rng.sample(tagged, min(args.tag_proposals, len(tagged))):
        record = records[sid]
        details = {d["tag"]: d for d in record.get("tag_details") or []}
        for tag in record_concepts(record):
            keywords = ", ".join(details.get(tag, {}).get("matched_keywords") or [])
            tag_rows.append([sid, tag, "", "", record.get("title", ""), keywords,
                             snippet(record.get("description_clean")), proposal_url(record)])
    write_tsv(args.tags_sheet,
              ["doc_id", "tag", "correct", "note", "title", "matched_keywords", "snippet", "url"],
              tag_rows, args.force)

    # Links: sample (proposal, resource) pairs from what the app shows (top 3 per proposal).
    resources = {}
    if Path(args.resources).exists():
        resources = {r["url"]: r for r in read_jsonl(args.resources)}
    pairs = []
    for row in read_jsonl(args.links):
        for rank, link in enumerate((row.get("related_resources") or [])[:SHOWN_LINKS], start=1):
            if row["submission_id"] in records:
                pairs.append((row["submission_id"], rank, link))
    pairs.sort(key=lambda p: (p[0], p[1]))
    link_rows = []
    for sid, rank, link in rng.sample(pairs, min(args.links_n, len(pairs))):
        record = records[sid]
        fetched = resources.get(link["url"], {})
        about = fetched.get("description") or fetched.get("text") or ""
        link_rows.append([sid, rank, link.get("score", ""), "", "", record.get("title", ""),
                          link.get("title") or fetched.get("title", ""), link["url"], snippet(about, 200),
                          snippet(record.get("description_clean")), proposal_url(record)])
    write_tsv(args.links_sheet,
              ["doc_id", "rank", "link_score", "correct", "note", "proposal_title", "resource_title",
               "resource_url", "resource_about", "proposal_snippet", "proposal_url"],
              link_rows, args.force)
    print("Fill in the 'correct' column with 1 or 0, then run: python3 scripts/evaluate_tags_links.py score")


def read_labels(path):
    if not Path(path).exists():
        sys.exit("%s not found. Run the 'sheets' command first." % path)
    with Path(path).open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    labeled = [r for r in rows if (r.get("correct") or "").strip() in ("0", "1")]
    return rows, labeled


def precision(rows):
    return sum(int(r["correct"]) for r in rows) / len(rows) if rows else float("nan")


def tag_scores(path):
    """(doc_id, tag) -> the tagger's score, to see which judged tags the app still shows."""
    if not Path(path).exists():
        return {}
    return {(r["submission_id"], d["tag"]): d.get("score", 0)
            for r in read_jsonl(path) for d in r.get("tag_details") or []}


def command_score(args):
    missing = 0
    rows, labeled = read_labels(args.tags_sheet)
    missing += len(rows) - len(labeled)
    print("CONCEPT TAGS  (%d of %d rows labeled)" % (len(labeled), len(rows)))
    if labeled:
        print("  precision: %.3f  (%d / %d tags correct)" % (
            precision(labeled), sum(int(r["correct"]) for r in labeled), len(labeled)))
        by_tag = defaultdict(list)
        for r in labeled:
            by_tag[r["tag"]].append(r)
        scores = tag_scores(args.tags)
        shown = [r for r in labeled if scores.get((r["doc_id"], r["tag"]), 0) >= DISPLAY_TAG_SCORE]
        if scores:
            print("  shown in the app now (score >= %.1f): %.3f  (%d / %d)" % (
                DISPLAY_TAG_SCORE, precision(shown), sum(int(r["correct"]) for r in shown), len(shown)))
        print("  %-24s %5s %9s" % ("tag", "n", "precision"))
        for tag, group in sorted(by_tag.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            print("  %-24s %5d %9.2f" % (tag, len(group), precision(group)))

    rows, labeled = read_labels(args.links_sheet)
    missing += len(rows) - len(labeled)
    print("\nRESOURCE LINKS  (%d of %d rows labeled)" % (len(labeled), len(rows)))
    if labeled:
        top = [r for r in labeled if r["rank"] == "1"]
        print("  precision: %.3f  (%d / %d links relevant)" % (
            precision(labeled), sum(int(r["correct"]) for r in labeled), len(labeled)))
        print("  precision@1 (each proposal's top link): %.3f  (n = %d)" % (precision(top), len(top)))
        kept = [r for r in labeled if r["link_score"] and float(r["link_score"]) >= MIN_LINK_SCORE]
        print("  shown in the app now (score >= %.2f): %.3f  (%d / %d)" % (
            MIN_LINK_SCORE, precision(kept), sum(int(r["correct"]) for r in kept), len(kept)))
        bands = [("score >= 0.20", lambda s: s >= 0.20), ("0.15 - 0.20", lambda s: 0.15 <= s < 0.20),
                 ("0.10 - 0.15", lambda s: s < 0.15)]
        for name, test in bands:
            group = [r for r in labeled if r["link_score"] and test(float(r["link_score"]))]
            if group:
                print("  %-14s n = %3d  precision %.2f" % (name, len(group), precision(group)))

    if missing:
        print("\n%d unlabeled rows are left out; finish them for the final numbers." % missing)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sheets = sub.add_parser("sheets", help="Write the tag and link labeling sheets")
    sheets.add_argument("--tags", default=str(PROCESSED / "proposals_tagged.jsonl"))
    sheets.add_argument("--links", default=str(PROCESSED / "proposal_related_resources.jsonl"))
    sheets.add_argument("--resources", default=str(REPO_ROOT / "data" / "resources" / "resources.jsonl"))
    sheets.add_argument("--tag-proposals", type=int, default=20, help="proposals sampled for tags (~3 tags each)")
    sheets.add_argument("--links-n", type=int, default=40, help="(proposal, resource) pairs sampled")
    sheets.add_argument("--seed", type=int, default=410)
    sheets.add_argument("--force", action="store_true")
    score = sub.add_parser("score", help="Score the labeled sheets")
    score.add_argument("--tags", default=str(PROCESSED / "proposals_tagged.jsonl"))
    for p in (sheets, score):
        p.add_argument("--tags-sheet", type=Path, default=TAGS_SHEET)
        p.add_argument("--links-sheet", type=Path, default=LINKS_SHEET)
    args = parser.parse_args()
    (command_sheets if args.command == "sheets" else command_score)(args)


if __name__ == "__main__":
    main()
