"""Concept-match API: field-weighted BM25 (+ optional RM3) over the CS410 proposals,
with LDA concept tags, related resources and similar proposals.

GET /api/concept-match/search?query=...&rm3=1&concepts=1&tag=bm25&k=10
GET /api/concept-match/similar?id=<submission_id>&k=5
GET /api/concept-match/tags
"""

import traceback

from flask import Blueprint, request

from app.helpers.helpers import token_required, response, Status
from app.ir.concept_search import DataNotReady, get_concept_search

concept_match = Blueprint("concept_match", __name__)


def _int_arg(name, default, low=1, high=50):
    try:
        return max(low, min(high, int(request.args.get(name, default))))
    except (TypeError, ValueError):
        return default


def _service():
    try:
        return get_concept_search(), None
    except DataNotReady as e:
        return None, response.error(str(e), Status.INTERNAL_SERVER_ERROR)


@concept_match.route("/api/concept-match/search", methods=["GET"])
@token_required
def concept_search(current_user):
    service, error = _service()
    if error:
        return error
    try:
        query = request.args.get("query", "").strip()[:200]
        use_rm3 = request.args.get("rm3", "0").lower() in ("1", "true", "yes")
        use_concepts = request.args.get("concepts", "1").lower() in ("1", "true", "yes")
        tag = request.args.get("tag") or None
        return response.success(service.search(query, k=_int_arg("k", 10), use_rm3=use_rm3, tag=tag,
                                               use_concepts=use_concepts), Status.OK)
    except Exception:
        traceback.print_exc()
        return response.error("Concept search failed, please try again.", Status.INTERNAL_SERVER_ERROR)


@concept_match.route("/api/concept-match/similar", methods=["GET"])
@token_required
def concept_similar(current_user):
    service, error = _service()
    if error:
        return error
    submission_id = request.args.get("id", "")
    try:
        return response.success(service.similar(submission_id, k=_int_arg("k", 5, high=20)), Status.OK)
    except KeyError:
        return response.error("Unknown proposal id.", Status.NOT_FOUND)
    except Exception:
        traceback.print_exc()
        return response.error("Could not find similar proposals.", Status.INTERNAL_SERVER_ERROR)


@concept_match.route("/api/concept-match/tags", methods=["GET"])
@token_required
def concept_tags(current_user):
    service, error = _service()
    if error:
        return error
    return response.success({"tags": service.tags(), "proposals": len(service.records),
                             "source": service.source}, Status.OK)
