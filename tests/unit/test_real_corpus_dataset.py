"""The real-document golden set and its source list stay consistent (no network needed)."""

from __future__ import annotations

import re

from packages.evaluation import metrics as M
from packages.evaluation.corpus import USERS
from packages.evaluation.dataset import SLICES, load
from packages.evaluation.real_corpus import MANIFEST_FIELDS, load_sources
from packages.evaluation.runner import REAL_DATASET


def test_keyword_hit_alternatives_and_whole_tokens():
    assert M.keyword_hit("Notice of ninety days", "90|ninety")
    assert M.keyword_hit("The code is SC.", "SC")
    assert not M.keyword_hit("Use the screen settings", "SC")  # short keyword: whole token only
    assert not M.keyword_hit("published in 2015", "15")  # numbers: whole token only
    assert M.keyword_hit("a minimum of 15 characters", "15")
    assert M.keyword_hit("This is a cyclical industry", "cycl")  # long keyword: substring
    assert not M.keyword_hit("anything", "")


def test_sources_are_complete_and_unique():
    src = load_sources()
    docs = src["documents"]
    keys = [d["key"] for d in docs]
    assert len(keys) == len(set(keys))
    assert len({d["file"] for d in docs}) == len(docs)
    users = {u[0]: tenant for tenant, members in USERS.items() for u in members}
    for d in docs:
        assert all(d.get(f) for f in MANIFEST_FIELDS if f != "acl"), d["key"]
        assert re.fullmatch(r"[0-9a-f]{64}", d["sha256"]), d["key"]
        assert d["dataset"] in src["datasets"]
        assert ("url" in d) != ("archive" in d and "member" in d), d["key"]
        assert d["archive"] in src["archives"] if "archive" in d else d["url"].startswith("https://")
        assert users[d["uploader"]] == d["tenant"], f"{d['key']}: uploader must belong to the tenant"
    for info in src["datasets"].values():
        assert info["license"] and info["homepage"].startswith("https://")


def test_real_golden_set_matches_the_sources():
    qs = load(REAL_DATASET)
    docs = {d["key"]: d for d in load_sources()["documents"]}
    emails = {u[0] for members in USERS.values() for u in members}
    assert len(qs) >= 100
    assert {q.slice for q in qs} == set(SLICES)
    assert {q.split for q in qs} == {"test", "validation"}
    for q in qs:
        assert q.user in emails, q.id
        for k in [*q.relevant_docs(), *q.forbidden_docs, *(q.scope_docs or [])]:
            assert k in docs, f"{q.id}: unknown document {k}"
        if q.must_abstain:
            assert not q.answer_keywords and not q.relevant, q.id
        else:
            assert q.relevant and all(r.pages for r in q.relevant), f"{q.id}: no ground-truth page"
        if q.slice == "acl" and q.must_abstain:
            assert q.forbidden_docs, q.id
        assert q.notes, f"{q.id}: provenance note missing"
    # every dataset contributes questions, and both NIST revisions are one versioned family
    used = {docs[k]["dataset"] for q in qs for k in q.relevant_docs()}
    assert used == set(load_sources()["datasets"])
    assert docs["nist_800_63b_rev3"]["family"] == docs["nist_800_63b_rev4"]["family"]
