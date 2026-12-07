"""Read the CS410 proposals straight from TextData's MongoDB, so Concept Match sees new,
edited and deleted submissions without re-running the offline pipeline.

Submissions live in the ``logs`` collection (title = ``explanation``, description =
``highlighted_text``); ``communities`` maps a user id to the community ids they shared it to.

Concept tags: a proposal the offline LDA pipeline already tagged keeps its LDA tags (matched by
submission id, or by title + description when the ids differ, e.g. a local copy of textdata.org).
Anything newer is tagged in-process with the tagger's keyword and hashtag signals, which is what
decides the tags in practice (the LDA topic term adds at most ~0.03), so the API needs no tomotopy.
"""

from typing import Dict, Iterable, List, Mapping, Optional, Tuple
import hashlib
import os
import re

from app.ir.concepts import DISPLAY_TAG_SCORE, load_taxonomy
from app.ir.tokenizer import tokenize

# "CS410 Fall 2026" on textdata.org, and the name scripts/load_snapshot.py gives the local copy.
CS410_COMMUNITY_ID = "6a8e5f4ca8567d79c2f60b30"
CS410_COMMUNITY_NAMES = ("CS410 Fall 2026 (local)", "CS410 Fall 2026")

HASHTAG_RE = re.compile(r"#([A-Za-z0-9_-]+)")
TOP_K_TAGS = 5
HASHTAG_BOOST = 1.5          # same weights as app/lda/tagger.py
EXTRA_ANCHOR_WEIGHT = 0.5


# ---------- cleaning (kept in step with scripts/export_proposals.py) ----------

def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _strip_markdown_links(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text or "")
    return re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", text)


def clean_description(raw: Optional[str]) -> str:
    text = _strip_markdown_links(str(raw or ""))
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"www\.\S+", " ", text)
    text = re.sub(r"[#*_`>]", " ", text.replace("\r", "\n"))
    return _normalize_whitespace(re.sub(r"\n+", " ", text))


def extract_hashtags(text: Optional[str]) -> List[str]:
    return sorted({t.lower() for t in HASHTAG_RE.findall(str(text or ""))})


def content_key(title: str, description_clean: str) -> str:
    """Identifies the same proposal across databases (textdata.org vs a local copy)."""
    text = (_normalize_whitespace(title) + "|" + _normalize_whitespace(description_clean)[:300]).lower()
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


# ---------- tagging new proposals ----------

def _match_anchor(anchor: str, tokens: set) -> bool:
    """Same matching as app/lda/tagger.match_anchor: "tf-idf" also matches "tfidf" and "tf" + "idf"."""
    if anchor in tokens:
        return True
    if "-" in anchor:
        if anchor.replace("-", "") in tokens:
            return True
        parts = [p for p in anchor.split("-") if p]
        return bool(parts) and all(p in tokens for p in parts)
    return False


def keyword_tag_details(tokens: Iterable[str], hashtags: Iterable[str],
                        taxonomy: Optional[Mapping[str, Iterable[str]]] = None,
                        top_k: int = TOP_K_TAGS) -> List[dict]:
    """The tagger's score without the LDA topic term: L + 1.5 * H.

    L = 1 + 0.5 * (m - 1) for m matched anchor words (0 if none); H = 1 if the author already
    used the concept as a hashtag.
    """
    taxonomy = taxonomy if taxonomy is not None else load_taxonomy()
    token_set = {t.lower() for t in tokens}
    tag_set = {h.lower().lstrip("#") for h in hashtags}
    scored = []
    for concept, anchors in taxonomy.items():
        anchors = set(anchors) | {concept}
        matched = sorted(a for a in anchors if _match_anchor(a, token_set))
        lexical = 1.0 + EXTRA_ANCHOR_WEIGHT * (len(matched) - 1) if matched else 0.0
        boost = HASHTAG_BOOST if (concept in tag_set or concept.replace("-", "") in tag_set) else 0.0
        score = lexical + boost
        if score > 0:
            scored.append({"tag": concept, "score": round(score, 4), "matched_keywords": matched})
    scored.sort(key=lambda d: (-d["score"], d["tag"]))
    return scored[:top_k]


# ---------- reading the database ----------

def resolve_community_id(db) -> Optional[str]:
    """CONCEPT_MATCH_COMMUNITY_ID, else textdata.org's CS410 community, else the local copy by name."""
    from bson import ObjectId

    configured = os.environ.get("CONCEPT_MATCH_COMMUNITY_ID")
    if configured:
        return configured
    if db.communities.find_one({"_id": ObjectId(CS410_COMMUNITY_ID)}, {"_id": 1}):
        return CS410_COMMUNITY_ID
    for name in CS410_COMMUNITY_NAMES:
        found = db.communities.find_one({"name": name}, {"_id": 1})
        if found:
            return str(found["_id"])
    return None


def fetch_submissions(db, community_id: str) -> List[dict]:
    """Every non-deleted submission shared to the community, with only the fields search needs."""
    from bson import ObjectId

    cid = ObjectId(community_id)
    pipeline = [
        {"$match": {"deleted": {"$ne": True}}},
        {"$match": {"$expr": {"$in": [cid, {"$reduce": {
            "input": {"$map": {"input": {"$objectToArray": {"$ifNull": ["$communities", {}]}},
                               "as": "kv", "in": "$$kv.v"}},
            "initialValue": [],
            "in": {"$concatArrays": ["$$value", {"$cond": [{"$isArray": "$$this"}, "$$this", ["$$this"]]}]}}}]}}},
        {"$project": {"explanation": 1, "highlighted_text": 1, "source_url": 1, "time": 1, "concept_tag_details": 1}},
    ]
    return list(db.logs.aggregate(pipeline))


def submission_to_record(doc: Mapping) -> dict:
    """One ``logs`` document -> the record shape the BM25F index and the API use."""
    sid = str(doc["_id"])
    title_raw = doc.get("explanation") or ""
    description_raw = doc.get("highlighted_text") or ""
    title = _normalize_whitespace(_strip_markdown_links(title_raw))
    description_clean = clean_description(description_raw)
    return {
        "submission_id": sid,
        "title": title,
        "description_raw": str(description_raw).strip(),
        "description_clean": description_clean,
        "hashtags": extract_hashtags(title_raw + " " + description_raw),
        "source_url": (doc.get("source_url") or "").strip(),
        "submission_url": "/submissions/" + sid,
        "time": doc.get("time"),
    }


class OfflineEnrichment:
    """LDA tags and linked resources from the offline pipeline, looked up by id or by content."""

    def __init__(self, tagged: Iterable[Mapping] = (), resources: Optional[Mapping[str, list]] = None):
        resources = resources or {}
        self.by_id: Dict[str, Tuple[list, list]] = {}
        self.by_key: Dict[str, Tuple[list, list]] = {}
        # Which submissions the exporter folded into a project: progress reports (by id and by
        # content, since a local copy of TextData has new ids) and duplicate proposals (by id).
        self.report_parent_by_id: Dict[str, str] = {}
        self.report_parent_by_key: Dict[str, str] = {}
        self.report_flags: Dict[str, dict] = {}
        self.duplicate_parent_by_id: Dict[str, str] = {}
        for record in tagged:
            sid = record.get("submission_id")
            value = (record.get("tag_details") or [], resources.get(sid, []))
            key = content_key(record.get("title") or "", record.get("description_clean") or "")
            self.by_id[sid] = value
            self.by_key[key] = value
            for report in record.get("progress_reports") or []:
                rid = str(report.get("submission_id") or "")
                rkey = content_key(report.get("title") or "", report.get("description_clean") or "")
                flags = {name: report[name] for name in ("duplicate_of", "text_already_in_canonical") if report.get(name)}
                self.report_parent_by_key[rkey] = key
                self.report_flags[rkey] = flags
                if rid:
                    self.report_parent_by_id[rid] = sid
                    self.report_flags[rid] = flags
            for did in record.get("duplicate_submission_ids") or []:
                self.duplicate_parent_by_id[str(did)] = sid

    def lookup(self, record: Mapping) -> Optional[Tuple[list, list]]:
        hit = self.by_id.get(record["submission_id"])
        if hit is None:
            hit = self.by_key.get(content_key(record["title"], record["description_clean"]))
        return hit


def build_records(docs: Iterable[Mapping], enrichment: OfflineEnrichment,
                  stopwords=()) -> Tuple[Dict[str, dict], Dict[str, list]]:
    """Records keyed by submission id, plus related resources; tags from LDA where known."""
    records: Dict[str, dict] = {}
    resources: Dict[str, list] = {}
    for doc in docs:
        record = submission_to_record(doc)
        hit = enrichment.lookup(record)
        if hit and hit[0]:
            record["tag_details"], record["tag_source"] = hit[0], "lda"
        elif doc.get("concept_tag_details") is not None:      # tagged when it was submitted
            record["tag_details"], record["tag_source"] = list(doc["concept_tag_details"]), "keywords"
        else:
            tokens = tokenize(record["title"] + " " + record["description_clean"], stopwords)
            record["tag_details"], record["tag_source"] = keyword_tag_details(tokens, record["hashtags"]), "keywords"
        if hit and hit[1]:
            resources[record["submission_id"]] = hit[1]
        records[record["submission_id"]] = record
    consolidate(records, resources, enrichment)
    return records, resources


def _time_key(record: Mapping):
    try:
        return (0, float(record.get("time")), record["submission_id"])
    except (TypeError, ValueError):
        return (1, 0.0, record["submission_id"])


def consolidate(records: Dict[str, dict], resources: Dict[str, list], enrichment: OfflineEnrichment) -> None:
    """Fold progress reports and duplicate proposals into their project, as the exporter does.

    Works from the exporter's reviewed mapping (carried in proposals_tagged.jsonl), so live search
    indexes the same project documents as the offline evaluation. A report whose proposal is not
    live (deleted, or not shared to the community) stays a document of its own, and a report
    submitted after the last export is not merged until the mapping knows about it.
    """
    by_key = {content_key(r["title"], r["description_clean"]): sid for sid, r in records.items()}
    for sid in sorted(records, key=lambda s: _time_key(records[s])):
        record = records.get(sid)
        if record is None:
            continue
        key = content_key(record["title"], record["description_clean"])
        parent_id = enrichment.report_parent_by_id.get(sid)
        if parent_id not in records:
            parent_id = by_key.get(enrichment.report_parent_by_key.get(key, ""))
        if parent_id and parent_id != sid and parent_id in records:
            parent = records[parent_id]
            flags = enrichment.report_flags.get(sid) or enrichment.report_flags.get(key) or {}
            report = {name: record.get(name) for name in
                      ("submission_id", "title", "time", "description_clean", "submission_url", "source_url")}
            report.update(flags)
            parent.setdefault("progress_reports", []).append(report)
            parent.setdefault("source_submission_ids", [parent_id]).append(sid)
            parent["hashtags"] = sorted(set(parent.get("hashtags") or []) | set(record.get("hashtags") or []))
        else:
            parent_id = enrichment.duplicate_parent_by_id.get(sid)
            if not parent_id or parent_id == sid or parent_id not in records:
                continue
            records[parent_id].setdefault("duplicate_submission_ids", []).append(sid)
        del records[sid]
        resources.pop(sid, None)


def _shared_to(communities, community_id: str) -> bool:
    """True if a submission's ``communities`` ({user id: [community ids]}, or one id) include community_id."""
    if isinstance(communities, Mapping):
        return any(str(c) == community_id for ids in communities.values() for c in (ids or []))
    return communities is not None and str(communities) == community_id


def tag_submission(db, submission_id, title: str, description: str, communities, stopwords=()) -> Optional[List[str]]:
    """Tag a CS410 submission when it is created or edited, and store the tags on it.

    Saves ``concept_tag_details`` (every scored concept) and ``concept_tags`` (the ones shown to
    users) on the ``logs`` document. Submissions to other communities are left alone (None).
    """
    community_id = resolve_community_id(db)
    if community_id is None or not _shared_to(communities, community_id):
        return None
    record = submission_to_record({"_id": submission_id, "explanation": title, "highlighted_text": description})
    tokens = tokenize(record["title"] + " " + record["description_clean"], stopwords)
    details = keyword_tag_details(tokens, record["hashtags"])
    shown = [d["tag"] for d in details if d["score"] >= DISPLAY_TAG_SCORE]
    db.logs.update_one({"_id": submission_id}, {"$set": {"concept_tag_details": details, "concept_tags": shown}})
    return shown


def fingerprint(docs: Iterable[Mapping]) -> str:
    """Changes whenever a submission is added, removed or edited."""
    h = hashlib.sha1()
    for doc in sorted(docs, key=lambda d: str(d["_id"])):
        h.update(("%s|%s|%s\n" % (doc["_id"], doc.get("explanation") or "", doc.get("highlighted_text") or "")).encode("utf-8"))
    return h.hexdigest()


__all__ = ["OfflineEnrichment", "build_records", "consolidate", "fetch_submissions", "fingerprint", "tag_submission",
           "keyword_tag_details", "resolve_community_id", "submission_to_record"]
