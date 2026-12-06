"""Concept-match search over the team's processed proposal files.

Loads the offline pipeline's output once and serves three things to the website:
  - search(query): field-weighted BM25 over title, hashtags, concept tags and description, with the
    query mapped to CS410 concepts (optionally + RM3), returning each proposal's concept tags,
    related resources and the fields the query matched
  - similar(submission_id): proposals that cover the same concepts as a given one
  - tags(): concept tag counts, for filtering

Data files (written by scripts/export_proposals.py, preprocess_proposals.py, train_lda.py and
link_resources.py) are read from CONCEPT_MATCH_DATA_DIR, else data/processed next to the backend.
"""

from pathlib import Path
from typing import Dict, List, Optional
import json
import os
import threading

from app.ir.bm25f import BM25FIndex, proposal_fields
from app.ir.concepts import query_concepts, record_concepts
from app.ir.rm3 import RM3Config, rm3_search
from app.ir.tokenizer import load_stopwords, tokenize

# Words from the TextData submission template; never useful as RM3 expansion terms.
TEMPLATE_TERMS = frozenset({"fa2026", "techreview", "tech", "review", "pitch", "project", "proposal",
                            "progress", "report", "cs410", "submission"})
SNIPPET_CHARS = 280
BACKEND_DIR = Path(__file__).resolve().parents[2]


def default_data_dir() -> Path:
    env = os.environ.get("CONCEPT_MATCH_DATA_DIR")
    if env:
        return Path(env)
    for candidate in (BACKEND_DIR / "data" / "processed", BACKEND_DIR.parent / "data" / "processed"):
        if candidate.exists():
            return candidate
    return BACKEND_DIR.parent / "data" / "processed"


class DataNotReady(Exception):
    """The processed files have not been generated yet."""


def _read_jsonl(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _snippet(text: str) -> str:
    text = (text or "").strip()
    if len(text) <= SNIPPET_CHARS:
        return text
    return text[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "…"


class ConceptSearch:
    def __init__(self, data_dir: Optional[Path] = None, stopwords_path: Optional[Path] = None):
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        tagged = self.data_dir / "proposals_tagged.jsonl"
        plain = self.data_dir / "proposals_preprocessed.jsonl"
        source = tagged if tagged.exists() else plain
        if not source.exists():
            raise DataNotReady(
                "No processed proposals in %s. Run scripts/export_proposals.py, "
                "scripts/preprocess_proposals.py and scripts/train_lda.py first." % self.data_dir)
        self.has_tags = source == tagged

        self.stopwords = load_stopwords(stopwords_path)
        self.records: Dict[str, dict] = {r["submission_id"]: r for r in _read_jsonl(source)}
        self.index = BM25FIndex.from_records(self.records, self.stopwords)

        self.resources: Dict[str, List[dict]] = {}
        links = self.data_dir / "proposal_related_resources.jsonl"
        if links.exists():
            for row in _read_jsonl(links):
                self.resources[row["submission_id"]] = row.get("related_resources") or []

    def _result(self, doc_id: str, score: float, terms: List[str]) -> dict:
        record = self.records[doc_id]
        return {
            "submission_id": doc_id,
            "title": record.get("title") or "(untitled)",
            "snippet": _snippet(record.get("description_clean")),
            "score": round(score, 3),
            "url": record.get("submission_url") or "",
            "hashtags": record.get("hashtags") or [],
            "concept_tags": record_concepts(record),
            "related_resources": self.resources.get(doc_id, [])[:3],
            "matched_fields": self.index.matched_fields(doc_id, terms),
        }

    def concepts_for(self, terms: List[str]) -> List[str]:
        """CS410 concepts a query is about, e.g. ["rocchio"] -> ["relevance-feedback"]."""
        n = self.index.num_docs or 1
        return query_concepts(terms, doc_freq_ratio=lambda term: self.index.doc_freq(term) / n)

    def search(self, query: str, k: int = 10, use_rm3: bool = False, tag: Optional[str] = None,
               use_concepts: bool = True, rm3_config: Optional[RM3Config] = None) -> dict:
        terms = tokenize(query, self.stopwords)
        if not terms:
            return {"query": query, "terms": [], "concepts": [], "expansion_terms": [], "results": []}
        concepts = self.concepts_for(terms) if use_concepts else []
        query_terms = terms + concepts       # concept tags only occur in the tags field
        expansion: List[dict] = []
        depth = None if tag else k
        if use_rm3:
            config = rm3_config or RM3Config(exclude_terms=TEMPLATE_TERMS)
            rm3 = rm3_search(self.index, query_terms, k=depth, config=config)
            ranked = rm3.results
            expansion = [{"term": t, "weight": round(w, 3)} for t, w in rm3.expansion_terms]
        else:
            ranked = self.index.search(query_terms, k=depth)
        if tag:
            ranked = [(d, s) for d, s in ranked if tag in record_concepts(self.records[d])][:k]
        match_terms = query_terms + [e["term"] for e in expansion]
        return {
            "query": query,
            "terms": terms,
            "concepts": concepts,
            "expansion_terms": expansion,
            "results": [self._result(d, s, match_terms) for d, s in ranked],
        }

    def similar(self, submission_id: str, k: int = 5) -> dict:
        """Proposals most like this one: its title, hashtags and concept tags used as a query."""
        record = self.records.get(submission_id)
        if record is None:
            raise KeyError(submission_id)
        fields = proposal_fields(record, self.stopwords)
        query: Dict[str, float] = {}
        for term in fields["title"]:
            query[term] = query.get(term, 0.0) + 2.0
        for term in fields["hashtags"]:
            query[term] = query.get(term, 0.0) + 1.0
        for tag in record_concepts(record):
            query[tag] = query.get(tag, 0.0) + 1.0
        ranked = [(d, s) for d, s in self.index.search(query, k=k + 1) if d != submission_id][:k]
        terms = list(query)
        return {"submission_id": submission_id, "title": record.get("title"),
                "results": [self._result(d, s, terms) for d, s in ranked]}

    def tags(self) -> List[dict]:
        counts: Dict[str, int] = {}
        for record in self.records.values():
            for tag in record_concepts(record):
                counts[tag] = counts.get(tag, 0) + 1
        return [{"tag": t, "count": c} for t, c in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


_instance: Optional[ConceptSearch] = None
_lock = threading.Lock()


def get_concept_search() -> ConceptSearch:
    """Load the data and build the index once per process."""
    global _instance
    if _instance is None:
        with _lock:
            if _instance is None:
                _instance = ConceptSearch()
    return _instance
