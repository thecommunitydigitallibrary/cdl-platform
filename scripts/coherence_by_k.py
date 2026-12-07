#!/usr/bin/env python3
"""Compare LDA topic counts (K) by topic coherence, averaged over several random seeds.

Unlike ``train_lda.py --evaluate-k``, this only measures: it does not retrain the final model or
rewrite proposals_tagged.jsonl.

    python3 scripts/coherence_by_k.py
    python3 scripts/coherence_by_k.py --k-candidates 5,10,15 --seeds 42,7,410
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from backend.app.lda.coherence import evaluate_topic_counts  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", default=str(REPO_ROOT / "data/processed/proposals_preprocessed.jsonl"))
    parser.add_argument("--k-candidates", default="5,8,10,12,15,20")
    parser.add_argument("--seeds", default="42,7,410,1,2,3,4,5,6,8")
    parser.add_argument("--iterations", type=int, default=80)
    parser.add_argument("--burn-in", type=int, default=25)
    args = parser.parse_args()

    with open(args.input, encoding="utf-8") as handle:
        docs = [d for d in (json.loads(line).get("tokens") or [] for line in handle if line.strip()) if d]
    ks = [int(k) for k in args.k_candidates.split(",")]
    seeds = [int(s) for s in args.seeds.split(",")]

    runs = {k: [] for k in ks}
    for seed in seeds:
        for result in evaluate_topic_counts(docs, ks, iterations=args.iterations, burn_in=args.burn_in, seed=seed):
            runs[result["k"]].append(result)

    wins = {k: 0 for k in ks}
    for i in range(len(seeds)):
        wins[max(ks, key=lambda k: runs[k][i]["c_npmi"])] += 1

    print("%d proposals, %d seeds" % (len(docs), len(seeds)))
    print("%4s  %16s  %8s  %10s  %s" % ("K", "C_NPMI mean ± sd", "C_UMass", "perplexity", "best NPMI in # seeds"))
    for k in ks:
        npmi = [r["c_npmi"] for r in runs[k]]
        sd = statistics.stdev(npmi) if len(npmi) > 1 else 0.0
        print("%4d  %8.4f ± %.4f  %8.2f  %10.0f  %d" % (
            k, statistics.mean(npmi), sd, statistics.mean(r["c_umass"] for r in runs[k]),
            statistics.mean(r["perplexity"] for r in runs[k]), wins[k]))


if __name__ == "__main__":
    main()
