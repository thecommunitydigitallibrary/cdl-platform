"""Query-side tokenizer.

This must stay identical to ``normalize_tokens`` in
``scripts/preprocess_proposals.py``, which produces the ``tokens`` field the
index is built from. If the team adds stemming there, add it here too.
"""

from pathlib import Path
from typing import FrozenSet, Iterable, List, Optional
import re

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")

# Concept Match's own list: TextData's stopwords.txt plus CS410 template words (proposal, pitch,
# report, ...). Kept separate because backend/elastic/manage_data.py uses stopwords.txt for every
# community's search, where those words matter.
DEFAULT_STOPWORDS_PATH = Path(__file__).resolve().parents[2] / "concept_stopwords.txt"


def load_stopwords(path: Optional[Path] = None) -> FrozenSet[str]:
    """Load the shared stopword list (one term per line)."""
    path = Path(path) if path is not None else DEFAULT_STOPWORDS_PATH
    if not path.exists():
        return frozenset()
    lines = path.read_text(encoding="utf-8").splitlines()
    return frozenset(line.strip().lower() for line in lines if line.strip())


def stem(word: str) -> str:
    """Light suffix stripping, so "queries" ~ "query", "models"/"modeling" ~ "model", "tagged" ~ "tag".

    Deliberately conservative (an S-stemmer plus -ing/-ed): stems stay readable, because RM3 shows
    its expansion terms and the page shows which words matched. Words of 4 letters or fewer and
    hyphenated or numeric tokens are left alone.
    """
    if len(word) <= 4 or "-" in word or "'" in word or not word.isalpha():
        return word
    # 1. plurals
    if word.endswith("ies") and len(word) > 5:
        word = word[:-3] + "y"
    elif word.endswith(("sses", "ches", "shes", "xes")):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    # 2. -ing / -ed
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            base = word[: -len(suffix)]
            if base[-1] == base[-2] and base[-1] not in "lsz":
                base = base[:-1]          # "tagged" -> "tag", "embedding" -> "embed"
            return base
    return word


def tokenize(text: str, stopwords: Iterable[str] = (), stemmed: bool = False) -> List[str]:
    """Lowercase, split into word tokens, drop stopwords, and optionally stem."""
    if not isinstance(stopwords, (set, frozenset)):
        stopwords = frozenset(stopwords)
    tokens = [
        t
        for t in TOKEN_RE.findall((text or "").lower())
        if not t.isdigit() and t not in stopwords
    ]
    return [stem(t) for t in tokens] if stemmed else tokens
