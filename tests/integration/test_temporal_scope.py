"""A year mentioned in the question chooses between versions of a document; it does not remove a
single-version document that took effect later (a 2014 survey report describes 2013). An explicit
`as_of` from the caller stays strict. Found on the real corpus (Pew report, r_090)."""

from __future__ import annotations

from datetime import date

import pytest

from packages.answering.schemas import QueryRequest
from packages.evaluation.seed import seed_users
from tests.conftest import USERS, make_container, simple_pdf, upload

pytestmark = pytest.mark.integration


def _ask(c, user, question, **kw):
    return c.query_service.query(user, QueryRequest(question=question, persist=False, **kw))


def test_year_in_question_keeps_single_version_documents(tmp_path):
    c = make_container(tmp_path)
    admin = seed_users(c, USERS)["admin@acme.test"]
    report = simple_pdf(
        [
            [
                ("h2", "Survey results"),
                ("p", "In the 2013 survey, 59% of seniors reported that they go online."),
            ]
        ]
    )
    upload(c, admin, report, "survey.pdf", effective_from=date(2014, 4, 3))
    v1 = simple_pdf([[("h2", "Remote work"), ("p", "Employees may work remotely up to 2 days per week.")]])
    v2 = simple_pdf([[("h2", "Remote work"), ("p", "Employees may work remotely up to 3 days per week.")]])
    first = upload(c, admin, v1, "remote_v1.pdf", effective_from=date(2025, 3, 1))
    upload(c, admin, v2, "remote_v2.pdf", effective_from=date(2026, 2, 1), family_id=_family(c, first))

    r = _ask(c, admin, "What share of seniors went online in 2013?")
    assert not r.abstained and "59%" in r.answer

    # versions still follow the year in the question
    r = _ask(c, admin, "How many days per week could employees work remotely in 2025?")
    assert not r.abstained and "2 days" in r.answer
    # before the first version of a multi-version document there is nothing in force
    assert _ask(c, admin, "How many days per week could employees work remotely in 2024?").abstained
    # an explicit as_of from the caller is strict for every document
    assert _ask(c, admin, "What share of seniors went online?", as_of=date(2013, 12, 31)).abstained


def _family(c, res) -> str:
    from packages.db.models import Document

    with c.db.session_scope() as s:
        return str(s.get(Document, res.document_id).family_id)
