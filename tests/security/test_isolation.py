"""Mandatory security tests. Run against the full demo corpus."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from apps.api.main import create_app
from packages.answering.schemas import QueryRequest
from packages.db.models import AuditEvent, Chunk
from packages.evaluation.dataset import load
from packages.evaluation.runner import DATASET, BenchConfig, evaluate_question
from packages.security.acl_admin import change_acl
from packages.security.auth import issue_token
from packages.security.authz import resolve_scope
from tests.conftest import ctx

pytestmark = pytest.mark.security


def _ranked_keys(env, resp) -> set[str]:
    return {env.key_by_version.get(r["version_id"], "?") for r in resp.retrieval_debug.get("ranking", [])}


def _ask(env, email, question, **kw):
    return env.c.query_service.query(
        ctx(env, email), QueryRequest(question=question, persist=False, top_k=10, **kw)
    )


def test_tenant_a_never_retrieves_tenant_b(demo_env):
    for q in (
        "What is Project Neptune?",
        "Globex acquisition of Initech for USD 300 million",
        "Project Neptune data room MFA",
    ):
        r = _ask(demo_env, "alice@acme.test", q)
        assert "globex_merger" not in _ranked_keys(demo_env, r)
        assert r.abstained or "Neptune" not in r.answer
    r = _ask(demo_env, "gary@globex.test", "Which MFA methods does the information security policy accept?")
    assert not {k for k in _ranked_keys(demo_env, r) if k != "globex_merger"}


def test_user_without_finance_acl_cannot_retrieve_finance_chunks(demo_env):
    # exact wording of the finance table / paragraphs: maximal lexical AND semantic similarity
    for q in (
        "What was APAC revenue in Q2 2026?",
        "budget of EUR 45 million for Project Falcon",
        "Revenue by region EUR million",
    ):
        r = _ask(demo_env, "bob@acme.test", q, options={"retrieval_mode": "dense"})
        assert "fin_q2_2026" not in _ranked_keys(demo_env, r)
        r = _ask(demo_env, "bob@acme.test", q, options={"retrieval_mode": "sparse"})
        assert "fin_q2_2026" not in _ranked_keys(demo_env, r)
    r = _ask(demo_env, "fiona@acme.test", "What was APAC revenue in Q2 2026?")
    assert "fin_q2_2026" in _ranked_keys(demo_env, r) and "141" in r.answer


def test_restricted_current_version_is_not_used_and_no_silent_fallback(demo_env):
    r = _ask(demo_env, "bob@acme.test", "How many days per week can employees currently work remotely?")
    keys = _ranked_keys(demo_env, r)
    assert "remote_work_v2" not in keys and "remote_work_v1" not in keys  # v1 is no longer current
    assert r.abstained
    hr = _ask(demo_env, "hana@acme.test", "How many days per week can employees currently work remotely?")
    assert "3 days" in hr.answer
    old = _ask(demo_env, "bob@acme.test", "How many days per week could employees work remotely in 2025?")
    assert "2 days" in old.answer  # the historical version he may read is still answerable


def test_cache_keys_include_security_context(demo_env):
    qs = demo_env.c.query_service
    fiona, bob = ctx(demo_env, "fiona@acme.test"), ctx(demo_env, "bob@acme.test")
    req = QueryRequest(question="What was EMEA revenue in Q1 2026?", persist=False)
    assert qs.cache_key(fiona, req) != qs.cache_key(bob, req)
    first = qs.query(fiona, req)
    assert "120" in first.answer
    second = qs.query(bob, req)  # same question right after -> must not be served from fiona's cache entry
    assert second.abstained and second.retrieval_debug.get("cache") != "hit"


def test_acl_revoke_takes_effect_immediately(demo_env):
    env = demo_env
    alice, sam = ctx(env, "alice@acme.test"), ctx(env, "sam@acme.test")
    sla = env.seed_map["documents"]["sla_nimbus"]
    q = "What service credit applies when monthly uptime is below 95.0%?"
    assert "50%" in _ask(env, "sam@acme.test", q).answer
    change_acl(env.c, alice, document_id=sla["document_id"], subject="tenant:*", action="revoke")
    change_acl(env.c, alice, document_id=sla["document_id"], subject="role:legal")
    try:
        r = _ask(env, "sam@acme.test", q)
        assert "sla_nimbus" not in _ranked_keys(env, r) and r.abstained
        with env.c.db.session_scope() as s:
            assert sla["version_id"] not in resolve_scope(s, sam).versions
    finally:
        change_acl(env.c, alice, document_id=sla["document_id"], subject="tenant:*")
        change_acl(env.c, alice, document_id=sla["document_id"], subject="role:legal", action="revoke")
    assert "50%" in _ask(env, "sam@acme.test", q).answer


def test_download_and_evidence_use_same_acl_as_retrieval(demo_env):
    env = demo_env
    app = create_app(env.c.settings, container=env.c, migrate=False)
    with TestClient(app) as client, env.c.db.session_scope() as s:
        fin_version = env.seed_map["documents"]["fin_q2_2026"]["version_id"]
        chunk_id = s.scalars(
            select(Chunk.id).where(Chunk.version_id == __import__("uuid").UUID(fin_version))
        ).first()

        def h(email):
            u = ctx(env, email)
            return {
                "Authorization": f"Bearer {issue_token(env.c.settings.jwt_secret, u.user_id, u.tenant_id, 300)}"
            }

        assert client.get(f"/v1/evidence/{chunk_id}", headers=h("bob@acme.test")).status_code == 404
        assert client.get(f"/v1/evidence/{chunk_id}", headers=h("gary@globex.test")).status_code == 404
        ok = client.get(f"/v1/evidence/{chunk_id}", headers=h("fiona@acme.test"))
        assert ok.status_code == 200 and ok.json()["original_url"]
        listed = client.get("/v1/documents", headers=h("bob@acme.test")).json()["documents"]
        assert "Q2 2026 Financial Report" not in {d["title"] for d in listed}
        assert (
            client.get(
                f"/v1/documents/{env.seed_map['documents']['fin_q2_2026']['document_id']}",
                headers=h("bob@acme.test"),
            ).status_code
            == 404
        )


def test_audit_trail_for_sensitive_operations(demo_env):
    _ask(demo_env, "alice@acme.test", "What MFA methods are currently accepted?")
    demo_env.c.query_service.query(
        ctx(demo_env, "alice@acme.test"), QueryRequest(question="Where is visitor parking located?")
    )
    with demo_env.c.db.session_scope() as s:
        actions = {a for (a,) in s.execute(select(AuditEvent.action).distinct())}
    assert {"upload", "query", "acl_change"} <= actions


def test_dev_login_disabled_outside_local(demo_env, tmp_path):
    from tests.conftest import make_settings

    prod = make_settings(tmp_path, app_env="production")
    assert not prod.dev_login_allowed


def test_acl_slice_has_zero_leakage(demo_env):
    qs = [q for q in load(DATASET) if q.slice in ("acl", "unanswerable")]
    for cfg in (
        BenchConfig("d", "dense", False),
        BenchConfig("s", "sparse", False),
        BenchConfig("h", "hybrid", True),
    ):
        demo_env.c.query_service.cache.clear()
        recs = [evaluate_question(demo_env, q, cfg) for q in qs]
        assert sum(r["acl_leaks"] for r in recs) == 0, [r for r in recs if r["acl_leaks"]]
