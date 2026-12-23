from datetime import date

import pytest

from packages.query_intelligence.plan import QueryPlan
from packages.query_intelligence.router import parse_temporal, rewrite, route

TODAY = date(2026, 11, 16)


@pytest.mark.parametrize(
    "q,qtype",
    [
        ("What does SLA-NIM-2025-07 commit to for availability?", "exact_lookup"),
        ("What was APAC revenue in Q2 2026?", "table"),
        ("What trend does the active users chart show?", "visual"),
        ("What MFA methods are currently accepted?", "version"),
        ("What did the policy require for MFA in 2025?", "version"),
        ("Compare the security policy 2025 vs 2026 regarding MFA", "comparison"),
        ("Does the SLA contradict the contract on incident notification?", "multi_document"),
        ("Where can guests leave their cars?", "semantic_fact"),
    ],
)
def test_rule_routing(q, qtype):
    assert route(q, TODAY).query_type == qtype


def test_comparison_produces_two_temporal_scopes():
    plan = route("Compare the security policy 2025 vs 2026 regarding MFA", TODAY)
    assert [s.label for s in plan.comparison_scopes] == ["2025", "2026"]
    assert plan.comparison_scopes[0].as_of == date(2025, 12, 31)
    assert plan.comparison_scopes[1].as_of == TODAY  # current year -> today
    assert "2025" not in plan.rewritten_query and "mfa" in plan.rewritten_query.lower()


def test_temporal_parsing():
    assert parse_temporal("valid in 2024", TODAY)[0] == date(2024, 12, 31)
    assert parse_temporal("as of 2025-06-01", TODAY)[0] == date(2025, 6, 1)
    assert parse_temporal("on March 3, 2025", TODAY)[0] == date(2025, 3, 3)
    assert parse_temporal("current rules", TODAY) == (TODAY, "current", [])


def test_rewrite_keeps_content_years():
    assert "2026" in rewrite("What was APAC revenue in Q2 2026?")
    assert "2025" not in rewrite("What did the policy say in 2025?")


def test_identifier_queries_get_lexical_profile():
    plan = route("Who owns SEC-POL-014?", TODAY)
    assert plan.identifiers == ["SEC-POL-014"] and plan.retrieval_profile == "lexical_heavy"


def test_plan_cannot_carry_security_filters():
    plan = QueryPlan(
        rewritten_query="x", filters={"tenant_id": "other", "acl_subjects": ["*"], "as_of": "2025-01-01"}
    )
    assert plan.filters == {"as_of": "2025-01-01"}


def test_pages_the_question_points_at():
    from packages.query_intelligence.router import target_pages

    assert target_pages("What type of court is noted on the cover page?") == [1]
    assert target_pages("What is INF SERCRL LLP FAX No on page fourteen?") == [14]
    assert target_pages("Summarize page 12 and the first page") == [1, 12]
    assert target_pages("What does the web page say about pricing?") == []
