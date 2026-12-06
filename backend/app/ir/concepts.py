"""CS410 concept tags for search: read each proposal's tags, and map a query to concepts.

The concept taxonomy (tag -> anchor keywords) lives in app/lda/tagger.py. It is read from that
file's source rather than imported, so search does not depend on tomotopy or on the LDA package's
import paths.

A query maps to a concept when it names the concept ("relevance feedback" -> relevance-feedback),
hits two of its anchor keywords, or hits one rare anchor ("Rocchio" -> relevance-feedback). That
bridges vocabulary mismatch: a proposal about Rocchio is found by a search for relevance feedback,
and the other way round.
"""

from pathlib import Path
from typing import Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional
import ast

MIN_TAG_SCORE = 0.1          # tags scoring below this are the LDA model's near-zero filler
RARE_ANCHOR_RATIO = 0.05     # an anchor in at most 5% of proposals is distinctive on its own
TAXONOMY_SOURCE = Path(__file__).resolve().parents[1] / "lda" / "tagger.py"

_taxonomy_cache: Optional[Dict[str, FrozenSet[str]]] = None


def load_taxonomy(path: Optional[Path] = None) -> Dict[str, FrozenSet[str]]:
    """Read CS410_CONCEPT_TAXONOMY from the tagger's source without importing it."""
    global _taxonomy_cache
    if path is None and _taxonomy_cache is not None:
        return _taxonomy_cache
    source = Path(path) if path else TAXONOMY_SOURCE
    if not source.exists():
        return {}
    for node in ast.parse(source.read_text(encoding="utf-8")).body:
        target = node.target if isinstance(node, ast.AnnAssign) else (
            node.targets[0] if isinstance(node, ast.Assign) else None)
        if getattr(target, "id", None) == "CS410_CONCEPT_TAXONOMY":
            taxonomy = {tag: frozenset(anchors) for tag, anchors in ast.literal_eval(node.value).items()}
            if path is None:
                _taxonomy_cache = taxonomy
            return taxonomy
    return {}


def record_concepts(record: Mapping, min_score: float = MIN_TAG_SCORE) -> List[str]:
    """A proposal's concept tags, dropping low-scoring filler tags."""
    details = record.get("tag_details")
    if details:
        return [d["tag"] for d in details if d.get("score", 0) >= min_score]
    return list(record.get("inferred_concept_tags") or [])


def _stem(word: str) -> str:
    """Very light stemming so "model" matches "modeling" and "topics" matches "topic"."""
    for suffix in ("ing", "es", "s", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _stems(words: Iterable[str]) -> FrozenSet[str]:
    out = set()
    for word in words:
        out.add(_stem(word))
        if "-" in word:
            out.update(_stem(part) for part in word.split("-") if part)
            out.add(_stem(word.replace("-", "")))
    return frozenset(out)


def _anchor_hit(anchor: str, query_stems: FrozenSet[str]) -> bool:
    if _stem(anchor) in query_stems or _stem(anchor.replace("-", "")) in query_stems:
        return True
    parts = [p for p in anchor.split("-") if p]
    return len(parts) > 1 and all(_stem(p) in query_stems for p in parts)


def query_concepts(query_terms: Iterable[str], taxonomy: Optional[Mapping[str, FrozenSet[str]]] = None,
                   doc_freq_ratio: Optional[Callable[[str], float]] = None) -> List[str]:
    """Concept tags a query is about. doc_freq_ratio(term) -> share of proposals containing it."""
    taxonomy = load_taxonomy() if taxonomy is None else taxonomy
    query_stems = _stems(query_terms)
    if not query_stems:
        return []
    found = []
    for tag, anchors in taxonomy.items():
        if all(_stem(part) in query_stems for part in tag.split("-")):
            found.append(tag)
            continue
        hits = [a for a in anchors if _anchor_hit(a, query_stems)]
        if len(hits) >= 2:
            found.append(tag)
        elif hits and doc_freq_ratio is not None and any(doc_freq_ratio(a) <= RARE_ANCHOR_RATIO for a in hits):
            found.append(tag)
    return found
