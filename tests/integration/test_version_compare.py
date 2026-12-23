"""Comparing versions named by number ("revision 3 and revision 4", "v1 vs v2") instead of by year:
the two most recent readable versions of the document are compared. Found on the real corpus
(NIST SP 800-63B rev 3 vs rev 4), where these questions used to search only the current version."""

from __future__ import annotations

from datetime import date

import pytest

from packages.answering.schemas import QueryRequest
from packages.evaluation.seed import seed_users
from packages.query_intelligence.router import route
from packages.security.acl_admin import change_acl
from tests.conftest import USERS, make_container, simple_pdf, upload

pytestmark = pytest.mark.integration


def test_router_treats_revision_numbers_as_a_version_comparison():
    p = route("Are revision 3 and revision 4 of the badge policy consistent about the escort rule?")
    assert p.query_type == "comparison" and "consistency_check" in p.matched_rules
    assert "revision" not in p.rewritten_query.lower()
    p = route("How did the visitor rules change between version 1 and version 2?")
    assert p.query_type == "comparison" and "version_compare" in p.matched_rules
    # two different documents are still a cross-document check, not a version comparison
    assert route("Does the SLA conflict with the MSA contract?").query_type == "multi_document"


def _family(c, res) -> str:
    from packages.db.models import Document

    with c.db.session_scope() as s:
        return str(s.get(Document, res.document_id).family_id)


def test_version_numbers_compare_the_two_latest_readable_versions(tmp_path):
    c = make_container(tmp_path)
    users = seed_users(c, USERS)
    admin, viewer = users["admin@acme.test"], users["viewer@acme.test"]
    v1 = simple_pdf(
        [[("h2", "Visitors"), ("p", "Visitors must be escorted for visits longer than 2 hours.")]]
    )
    v2 = simple_pdf(
        [[("h2", "Visitors"), ("p", "Visitors must be escorted for visits longer than 4 hours.")]]
    )
    first = upload(c, admin, v1, "visitors_v1.pdf", effective_from=date(2024, 1, 1))
    second = upload(
        c, admin, v2, "visitors_v2.pdf", effective_from=date(2025, 1, 1), family_id=_family(c, first)
    )

    q = "How did the visitor escort rule change between version 1 and version 2?"
    r = c.query_service.query(admin, QueryRequest(question=q, persist=False))
    assert not r.abstained
    assert "2 hours" in r.answer and "4 hours" in r.answer
    assert {s["label"].split()[0] for s in r.comparison["scopes"]} == {"v1", "v2"}

    q = "Are version 1 and version 2 consistent about the visitor escort time?"
    r = c.query_service.query(admin, QueryRequest(question=q, persist=False))
    assert r.comparison["status"] == "potential_conflict"  # 2 hours vs 4 hours

    # a version the user may not read is never compared (version-level ACL replaces the document's)
    change_acl(
        c, admin, document_id=str(second.document_id), version_id=str(second.version_id), subject="role:admin"
    )
    r = c.query_service.query(viewer, QueryRequest(question=q, persist=False))
    assert "4 hours" not in r.answer
