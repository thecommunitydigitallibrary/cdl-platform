# LDA Topic Modeling and Concept Tagging

This pipeline trains a Latent Dirichlet Allocation (LDA) topic model using `tomotopy` to automatically infer canonical CS410 concept tags for past proposals and resolve vocabulary mismatches.

---

## End-to-End Workflow

### Step 1: Export Proposals from Snapshot
Exports raw proposals from the snapshot into normalized JSONL format.
```bash
python3 scripts/export_proposals.py
```

### Step 2: Preprocess Text
Cleans text, strips stopwords, and produces tokenized proposal records.
```bash
python3 scripts/preprocess_proposals.py
```

### Step 3: (Optional) Evaluate Topic Coherence
Tests candidate topic counts to find the best number of topics using coherence scores.
```bash
python3 scripts/train_lda.py --evaluate-k --k-candidates 5,7,10,14,18
```

#### Choosing K: results

Coherence for each K, averaged over 10 random seeds (the 588 proposals with text, 80 Gibbs iterations, 25 burn-in;
`python3 scripts/coherence_by_k.py` reproduces it without retraining the final model):

| K | C_NPMI (mean ± sd) | C_UMass | Best NPMI in # of 10 seeds |
| ---: | ---: | ---: | ---: |
| 5 | 0.004 ± 0.015 | -1.92 | 2 |
| 8 | 0.001 ± 0.015 | -2.11 | 2 |
| **10** | -0.003 ± 0.032 | -2.32 | **3** |
| 12 | -0.003 ± 0.012 | -2.32 | 0 |
| 15 | -0.003 ± 0.020 | -2.47 | 3 |
| 20 | -0.015 ± 0.017 | -2.83 | 0 |

Coherence does not separate K = 5 to 15: every mean NPMI is within about 0.005 of zero, well
inside the seed-to-seed spread, and a different K wins depending on the seed. K = 20 is clearly
worse. We kept **K = 10**: it is tied for the most seed wins and gives 22 concepts enough topics to
align with.

The near-zero NPMI matches what we saw in the tags. The proposals share one submission template,
so template words dominate every topic, and the topic signal adds at most 0.03 to a tag's score
(`docs/evaluation.md`). The keyword anchors, not the topics, decide the tags.

### Step 4: Train LDA Model and Tag Proposals
Trains the final model on preprocessed proposals and outputs the tagged dataset with inferred concept tags.
```bash
python3 scripts/train_lda.py --k 10
```
* Generates `data/processed/lda_model.bin` (trained model binary).
* Generates `data/processed/proposals_tagged.jsonl` (proposals enriched with `inferred_concept_tags`).

### Step 5: (Optional) Test Query Concept Tagging (Dev Only)
CLI tool for development and testing purposes only to verify how search queries map to canonical CS410 concept tags.
```bash
python3 scripts/infer_tags.py --text "Rocchio"
```

---

## Output Files

| File | Description |
| :--- | :--- |
| `data/processed/proposals_preprocessed.jsonl` | Cleaned and tokenized proposal corpus. |
| `data/processed/lda_model.bin` | Serialized tomotopy LDA model binary. |
| `data/processed/proposals_tagged.jsonl` | Final proposals with `inferred_concept_tags` for downstream BM25 indexing. |
