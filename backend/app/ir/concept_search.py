"""Concept-match search over the team's processed proposal files.

Loads the offline pipeline's output once and serves three things to the website:
  - search(query): field-weighted BM25 over title, hashtags, concept tags and description, with the
    query mapped to CS410 concepts (optionally + RM3), returning each proposal's concept tags,
    related resources and the fields the query matched
  - similar(submission_id): proposals that cover the same concepts as a given one
  - tags(): concept tag counts, for filtering

Where the proposals come from:
  - Inside the running app, straight from TextData's MongoDB (app/ir/live_corpus.py): every
    CS410 submission, re-read every CONCEPT_MATCH_REFRESH_SECONDS (default 30) and re-indexed when
    anything was added, edited or deleted. LDA tags and linked resources from the offline pipeline
    are reused where they exist; newer proposals are tagged by keywords and hashtags.
  - Otherwise (tests, scripts, CONCEPT_MATCH_SOURCE=files, or no CS410 community in the database),
    from the offline pipeline's files in CONCEPT_MATCH_DATA_DIR, else data/processed.
"""

from pathlib import Path
from typing import Dict, List, Optional
import json
import os
import threading
import time

from app.ir.bm25f import BM25FIndex, proposal_fields
from app.ir.concepts import display_concepts, query_concepts
from app.ir import live_corpus
from app.ir.rm3 import RM3Config, rm3_search
from app.ir.tokenizer import load_stopwords, stem, tokenize

# Words from the TextData submission template; never useful as RM3 expansion terms.
TEMPLATE_TERMS = frozenset({"fa2026", "techreview", "tech", "review", "pitch", "project", "proposal",
                            "progress", "report", "cs410", "submission"})
SNIPPET_CHARS = 280
# Related resources below this cosine score are mostly off-topic: in the link judgments, precision is
# 0.53 for scores under 0.15 and 0.76 for the rest (docs/evaluation.md).
MIN_LINK_SCORE = 0.15
BACKEND_DIR = Path(__file__).resolve().parents[2]


def default_data_dir() -> Path:
    env = os.environ.get("CONCEPT_MATCH_DATA_DIR")
    if env:
        return Path(env)
    for candidate in (BACKEND_DIR / "data" / "processed", BACKEND_DIR.parent / "data" / "processed"):
        if candidate.exists():
            return candidate
    return BACKEND_DIR.parent / "data" / "processed"


def load_resources(data_dir: Path) -> Dict[str, List[dict]]:
    links = Path(data_dir) / "proposal_related_resources.jsonl"
    if not links.exists():
        return {}
    return {row["submission_id"]: [r for r in row.get("related_resources") or []
                                   if r.get("score", 1.0) >= MIN_LINK_SCORE]
            for row in _read_jsonl(links)}


def load_enrichment(data_dir: Optional[Path] = None) -> "live_corpus.OfflineEnrichment":
    """The offline pipeline's LDA tags and resource links, if they have been generated."""
    data_dir = Path(data_dir) if data_dir else default_data_dir()
    tagged = data_dir / "proposals_tagged.jsonl"
    rows = _read_jsonl(tagged) if tagged.exists() else []
    return live_corpus.OfflineEnrichment(rows, load_resources(data_dir))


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
    def __init__(self, data_dir: Optional[Path] = None, stopwords_path: Optional[Path] = None,
                 records: Optional[Dict[str, dict]] = None, resources: Optional[Dict[str, List[dict]]] = None,
                 source: str = "files", stemmed: Optional[bool] = None):
        self.stopwords = load_stopwords(stopwords_path)
        self.source = source
        # Light stemming of indexed and query words, on by default (CONCEPT_MATCH_STEM=0 turns it off): it raised
        # nDCG@10 from 0.836 to 0.845 and MAP from 0.859 to 0.886 (docs/evaluation.md).
        self.stemmed = os.environ.get("CONCEPT_MATCH_STEM", "1") == "1" if stemmed is None else stemmed
        if records is not None:
            self.data_dir = None
            self.has_tags = True
            self.records = dict(records)
            self.resources = dict(resources or {})
        else:
            self.data_dir = Path(data_dir) if data_dir else default_data_dir()
            tagged = self.data_dir / "proposals_tagged.jsonl"
            plain = self.data_dir / "proposals_preprocessed.jsonl"
            src = tagged if tagged.exists() else plain
            if not src.exists():
                raise DataNotReady(
                    "No processed proposals in %s. Run scripts/export_proposals.py, "
                    "scripts/preprocess_proposals.py and scripts/train_lda.py first." % self.data_dir)
            self.has_tags = src == tagged
            self.records = {r["submission_id"]: r for r in _read_jsonl(src)}
            self.resources = load_resources(self.data_dir)
        self.index = BM25FIndex.from_records(self.records, self.stopwords, stemmed=self.stemmed)

    def _result(self, doc_id: str, score: float, terms: List[str]) -> dict:
        record = self.records[doc_id]
        return {
            "submission_id": doc_id,
            "title": record.get("title") or "(untitled)",
            "snippet": _snippet(record.get("description_clean")),
            "score": round(score, 3),
            "url": record.get("submission_url") or "",
            "hashtags": record.get("hashtags") or [],
            "concept_tags": display_concepts(record),
            "related_resources": self.resources.get(doc_id, [])[:3],
            "matched_fields": self.index.matched_fields(doc_id, terms),
        }

    def concepts_for(self, terms: List[str]) -> List[str]:
        """CS410 concepts a query is about, e.g. ["rocchio"] -> ["relevance-feedback"]."""
        n = self.index.num_docs or 1
        key = stem if self.stemmed else (lambda term: term)
        return query_concepts(terms, doc_freq_ratio=lambda term: self.index.doc_freq(key(term)) / n)

    def search(self, query: str, k: int = 10, use_rm3: bool = False, tag: Optional[str] = None,
               use_concepts: bool = True, rm3_config: Optional[RM3Config] = None) -> dict:
        terms = tokenize(query, self.stopwords)
        if not terms:
            return {"query": query, "terms": [], "concepts": [], "expansion_terms": [], "results": []}
        concepts = self.concepts_for(terms) if use_concepts else []
        words = [stem(t) for t in terms] if self.stemmed else terms
        query_terms = words + concepts       # concept tags only occur in the tags field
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
            ranked = [(d, s) for d, s in ranked if tag in display_concepts(self.records[d])][:k]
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
        fields = proposal_fields(record, self.stopwords, self.stemmed)
        query: Dict[str, float] = {}
        for term in fields["title"]:
            query[term] = query.get(term, 0.0) + 2.0
        for term in fields["hashtags"]:
            query[term] = query.get(term, 0.0) + 1.0
        for tag in display_concepts(record):
            query[tag] = query.get(tag, 0.0) + 1.0
        ranked = [(d, s) for d, s in self.index.search(query, k=k + 1) if d != submission_id][:k]
        terms = list(query)
        return {"submission_id": submission_id, "title": record.get("title"),
                "results": [self._result(d, s, terms) for d, s in ranked]}

    def tags(self) -> List[dict]:
        counts: Dict[str, int] = {}
        for record in self.records.values():
            for tag in display_concepts(record):
                counts[tag] = counts.get(tag, 0) + 1
        return [{"tag": t, "count": c} for t, c in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


REFRESH_SECONDS = float(os.environ.get("CONCEPT_MATCH_REFRESH_SECONDS", "30"))

_file_instance: Optional[ConceptSearch] = None
_live = {"instance": None, "fingerprint": None, "checked": 0.0, "community": None, "enrichment": None}
_lock = threading.Lock()


def _live_search(db) -> Optional[ConceptSearch]:
    """The index over the database's CS410 proposals, rebuilt when they change."""
    now = time.monotonic()
    if _live["instance"] is not None and now - _live["checked"] < REFRESH_SECONDS:
        return _live["instance"]
    with _lock:
        if _live["instance"] is not None and time.monotonic() - _live["checked"] < REFRESH_SECONDS:
            return _live["instance"]
        if _live["community"] is None:
            _live["community"] = live_corpus.resolve_community_id(db)
        if _live["community"] is None:
            return None
        docs = live_corpus.fetch_submissions(db, _live["community"])
        _live["checked"] = time.monotonic()
        if not docs:
            return None
        fp = live_corpus.fingerprint(docs)
        if fp != _live["fingerprint"]:
            if _live["enrichment"] is None:
                _live["enrichment"] = load_enrichment()
            stopwords = load_stopwords()
            records, resources = live_corpus.build_records(docs, _live["enrichment"], stopwords)
            _live["instance"] = ConceptSearch(records=records, resources=resources, source="database")
            _live["fingerprint"] = fp
        return _live["instance"]


def get_concept_search(db=None) -> ConceptSearch:
    """Live index over TextData's database when available, else the offline pipeline's files."""
    global _file_instance
    if os.environ.get("CONCEPT_MATCH_SOURCE", "database") != "files":
        try:
            if db is None:
                from app.db import get_db
                db = get_db()
            live = _live_search(db)
            if live is not None:
                return live
        except Exception as e:  # database down or unreachable: keep serving the files
            print("Concept Match: database unavailable, using offline files (%s)" % e)
    if _file_instance is None:
        with _lock:
            if _file_instance is None:
                _file_instance = ConceptSearch()
    return _file_instance
