"""Field-weighted BM25 (BM25F) for proposals: a title match counts more than a hashtag match,
a hashtag match more than a concept-tag match, and a concept-tag match more than a description match.

Each field gets its own weight w_f and length normalisation b_f. A term's weighted frequency is

    tf~(t, d) = sum over fields f of  w_f * tf_f(t, d) / ((1 - b_f) + b_f * len_f(d) / avglen_f)

and the score is the usual BM25 saturation applied once to the combined frequency:

    score(q, d) = sum over t in q of  qw(t) * idf(t) * tf~ * (k1 + 1) / (tf~ + k1)

(Robertson & Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond", 2009).
Saturating after the fields are combined keeps a word repeated across fields from being
counted as several independent matches.

BM25FIndex has the same surface as BM25Index, so RM3 (app.ir.rm3) works with either.
"""

from collections import Counter
from typing import Dict, Iterable, List, Mapping, Optional, Tuple
import math

from app.ir.bm25 import Query, as_weighted_query
from app.ir.concepts import record_concepts
from app.ir.tokenizer import tokenize

FIELDS = ("title", "hashtags", "tags", "description")
# "tags" holds the LDA concept tags as whole tokens (e.g. "relevance-feedback"); queries reach it
# through app.ir.concepts.query_concepts. Set its weight to 0 for plain BM25F.
DEFAULT_FIELD_WEIGHTS = {"title": 3.0, "hashtags": 2.0, "tags": 1.5, "description": 1.0}
# Titles, hashtag and tag lists are short and similar in length, so they get little or no normalisation.
DEFAULT_FIELD_B = {"title": 0.3, "hashtags": 0.3, "tags": 0.0, "description": 0.75}


def proposal_fields(record: Mapping, stopwords: Iterable[str] = (), stemmed: bool = False) -> Dict[str, List[str]]:
    """Tokenize a proposal record into its title, hashtag, concept-tag and description fields.

    With ``stemmed``, title, hashtag and description words are stemmed; concept tags never are.
    """
    stopwords = frozenset(stopwords)
    # "#information-retrieval" should match a query for "information retrieval".
    hashtags = " ".join(str(tag).replace("-", " ").replace("_", " ") for tag in record.get("hashtags") or [])
    return {
        "title": tokenize(record.get("title") or "", stopwords, stemmed),
        "hashtags": tokenize(hashtags, stopwords, stemmed),
        "tags": record_concepts(record),
        "description": tokenize(search_body(record), stopwords, stemmed),
    }


def search_body(record: Mapping) -> str:
    """The text BM25F indexes as the description: the proposal plus its merged progress reports.

    A project record (scripts/export_proposals.py, or the live path) keeps the proposal's own
    ``description_clean`` and lists its reports under ``progress_reports``. The report bodies go in
    the description field, not the title, so the title is still counted once. Reports marked
    ``text_already_in_canonical`` or ``duplicate_of`` another listed report add nothing, matching
    ``project_text``; ``project_body`` from the exporter, when present, is used as is.
    """
    if record.get("project_body") is not None:
        return str(record["project_body"])
    description = (record.get("description_clean") or "").strip()
    reports = record.get("progress_reports") or []
    report_ids = {report.get("submission_id") for report in reports}
    parts, seen = [description], {description}
    for report in reports:
        if report.get("text_already_in_canonical") or report.get("duplicate_of") in report_ids:
            continue
        body = (report.get("description_clean") or "").strip()
        if body and body not in seen:
            parts.append(body)
            seen.add(body)
    return " ".join(part for part in parts if part)


class BM25FIndex:
    """BM25F over pre-tokenized documents with title, hashtag and description fields."""

    def __init__(self, docs: Mapping[str, Mapping[str, List[str]]], k1: float = 1.2,
                 weights: Optional[Mapping[str, float]] = None, b: Optional[Mapping[str, float]] = None):
        self.k1 = k1
        self.weights = dict(DEFAULT_FIELD_WEIGHTS, **(weights or {}))
        self.b = dict(DEFAULT_FIELD_B, **(b or {}))
        self.fields = tuple(f for f in FIELDS if self.weights.get(f, 0) > 0)

        self._field_tf: Dict[str, Dict[str, Counter]] = {}
        self._field_len: Dict[str, Dict[str, int]] = {}
        self._tf: Dict[str, Counter] = {}
        self._postings: Dict[str, set] = {}
        for doc_id, fields in docs.items():
            self._field_tf[doc_id] = {f: Counter(fields.get(f) or []) for f in self.fields}
            self._field_len[doc_id] = {f: len(fields.get(f) or []) for f in self.fields}
            combined = Counter()
            for counts in self._field_tf[doc_id].values():
                combined.update(counts)
            self._tf[doc_id] = combined
            for term in combined:
                self._postings.setdefault(term, set()).add(doc_id)

        self.num_docs = len(self._tf)
        self.avg_field_length = {
            f: (sum(lengths[f] for lengths in self._field_len.values()) / self.num_docs) if self.num_docs else 0.0
            for f in self.fields
        }

    @classmethod
    def from_records(cls, records: Mapping[str, Mapping], stopwords: Iterable[str] = (), stemmed: bool = False,
                     **kwargs) -> "BM25FIndex":
        """Build an index from exported proposal records keyed by submission_id."""
        stopwords = frozenset(stopwords)
        return cls({doc_id: proposal_fields(record, stopwords, stemmed) for doc_id, record in records.items()},
                   **kwargs)

    # The surface RM3 relies on (same as BM25Index).
    def doc_term_counts(self, doc_id: str) -> Mapping[str, int]:
        return self._tf[doc_id]

    def doc_length(self, doc_id: str) -> int:
        return sum(self._field_len[doc_id].values())

    def doc_freq(self, term: str) -> int:
        return len(self._postings.get(term, ()))

    def idf(self, term: str) -> float:
        """Lucene-style BM25 IDF over whole documents; never negative."""
        df = self.doc_freq(term)
        return math.log(1.0 + (self.num_docs - df + 0.5) / (df + 0.5))

    def weighted_tf(self, term: str, doc_id: str) -> float:
        """tf~: the term's frequency in each field, length-normalised, weighted and summed."""
        total = 0.0
        for f in self.fields:
            tf = self._field_tf[doc_id][f].get(term, 0)
            if not tf:
                continue
            avg = self.avg_field_length[f] or 1.0
            norm = (1.0 - self.b[f]) + self.b[f] * self._field_len[doc_id][f] / avg
            total += self.weights[f] * tf / norm
        return total

    def search(self, query: Query, k: Optional[int] = 10) -> List[Tuple[str, float]]:
        """Rank documents for a query. ``k=None`` returns every matching document."""
        scores: Dict[str, float] = {}
        for term, weight in as_weighted_query(query).items():
            postings = self._postings.get(term)
            if not postings:
                continue
            idf = self.idf(term)
            for doc_id in postings:
                tf = self.weighted_tf(term, doc_id)
                scores[doc_id] = scores.get(doc_id, 0.0) + weight * idf * tf * (self.k1 + 1.0) / (tf + self.k1)
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return ranked if k is None else ranked[:k]

    def matched_fields(self, doc_id: str, terms: Iterable[str]) -> Dict[str, List[str]]:
        """Which query terms appear in which field of a document, for showing why it matched."""
        terms = list(dict.fromkeys(terms))
        out: Dict[str, List[str]] = {}
        for f in self.fields:
            hits = [t for t in terms if self._field_tf[doc_id][f].get(t)]
            if hits:
                out[f] = hits
        return out
