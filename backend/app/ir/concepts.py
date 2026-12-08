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
# Tags shown to users (result chips, filters, similar proposals) need more evidence: two anchor
# words, or one plus the author's own hashtag. In the tag judgments (docs/evaluation.md) this raises
# precision from 0.43 to 0.52. Ranking keeps every tag above MIN_TAG_SCORE, because the extra recall
# is what lifts nDCG@10 for queries worded differently from the proposals.
DISPLAY_TAG_SCORE = 1.5
# Concepts nearly every proposal mentions because the course template asks for them: every CS410
# proposal describes an evaluation plan, so "precision" or "nDCG" in the body says nothing about the
# topic (evaluation-metrics was right 0 of 5 times in the tag judgments). These are shown only when
# the title or the author's hashtags name them.
TEMPLATE_CONCEPTS = frozenset({"evaluation-metrics"})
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


def display_concepts(record: Mapping) -> List[str]:
    """The tags shown to users: only those with enough evidence (DISPLAY_TAG_SCORE, TEMPLATE_CONCEPTS)."""
    tags = record_concepts(record, DISPLAY_TAG_SCORE)
    if not TEMPLATE_CONCEPTS.intersection(tags):
        return tags
    named = _named_in_title_or_hashtags(record)
    return [t for t in tags if t not in TEMPLATE_CONCEPTS or t in named]


def _named_in_title_or_hashtags(record: Mapping) -> FrozenSet[str]:
    """Template concepts whose anchor words appear in the title or hashtags (not just the body)."""
    words = set(str(record.get("title") or "").lower().replace("-", " ").split())
    words |= {str(h).lower().lstrip("#") for h in record.get("hashtags") or []}
    taxonomy = load_taxonomy()
    named = set()
    for concept in TEMPLATE_CONCEPTS:
        anchors = set(taxonomy.get(concept, ())) | {concept, concept.replace("-", "")}
        if words & anchors:
            named.add(concept)
    return frozenset(named)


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
