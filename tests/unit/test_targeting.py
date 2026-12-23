"""Documents named in the question (packages/retrieval/targeting.py)."""

from __future__ import annotations

from datetime import date

from packages.retrieval.targeting import named_versions
from packages.security.authz import AccessScope, VersionInfo

TITLES = {
    "v_amd": "AMD Form 10-K FY2022",
    "v_pfizer": "Pfizer Form 10-Q Q2 2023",
    "v_boeing": "Boeing Form 10-K FY2022",
    "v_netgear": "NETGEAR / Ingram Distributor Agreement",
    "v_course": "Business Management and Entrepreneurship - Course Outline",
    "v_health": "Florida Department of Health - Strategic Plan 2016-2018",
}


def scope(titles=TITLES) -> AccessScope:
    s = AccessScope(tenant_id="t", subjects=["tenant:*"])
    for vid, title in titles.items():
        s.versions[vid] = VersionInfo(vid, vid, vid, title, 1, "f.pdf", "", date(2022, 1, 1), None, "")
    return s


def spread(counts: dict[str, int]):
    return lambda word: counts.get(word, 1)


def test_company_or_contract_named_in_the_question_is_found():
    assert named_versions("What drove revenue change as of the FY22 for AMD?", scope()) == {"v_amd"}
    assert named_versions(
        "How much notice is required to terminate the NETGEAR distributor agreement?", scope()
    ) == {"v_netgear"}


def test_document_type_words_years_and_periods_are_not_names():
    assert named_versions("Which agreement has a 10-K form for FY2022 and Q2?", scope()) == set()


def test_common_words_used_by_many_documents_are_not_names():
    q = "Which business segment of JnJ is treated as discontinued, as in Consumer Health?"
    # "business" and "health" are in two titles but also all over the corpus text
    assert named_versions(q, scope(), spread=spread({"business": 9, "health": 6})) == set()
    # a real name stays a name: few documents mention it
    assert named_versions("What did Boeing forecast?", scope(), spread=spread({"boeing": 2})) == {"v_boeing"}


def test_only_titles_inside_the_access_scope_are_considered():
    visible = {k: v for k, v in TITLES.items() if k != "v_amd"}  # the user cannot read the AMD filing
    assert named_versions("What drove revenue change for AMD?", scope(visible)) == set()


def test_a_match_covering_most_documents_is_ignored():
    titles = {f"v{i}": f"Acme report {i}" for i in range(6)}
    assert named_versions("What does Acme say?", scope(titles), max_df=10) == set()
