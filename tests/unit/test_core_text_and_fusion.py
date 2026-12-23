from packages.core.ids import deterministic_uuid, index_point_id
from packages.core.text import ID_RE, content_terms, numbers_in, split_sentences, stem, tokenize
from packages.indexing.base import ScoredPoint
from packages.retrieval.fusion import dedupe, diversify, rrf
from packages.retrieval.models import EvidenceCandidate


def test_tokenize_keeps_identifiers_whole_and_split():
    toks = tokenize("See SLA-NIM-2025-07 now")
    assert "sla-nim-2025-07" in toks and "nim" in toks and "2025" in toks


def test_stemming_normalizes_variants():
    assert stem("required") == stem("require") == stem("requirements")
    assert stem("notification") == stem("notify") == stem("notified")
    assert stem("retained") == stem("retain")


def test_content_terms_drop_stopwords():
    assert content_terms("What is the policy for MFA?") == ["mfa"]


def test_split_sentences_and_numbers():
    assert split_sentences("First one. Second two!\nThird") == ["First one.", "Second two!", "Third"]
    assert numbers_in("EUR 2,000,000 and 99.9% within 24 hours") == {"2000000", "99.9%", "24"}


def test_identifier_regex():
    assert ID_RE.findall("MSA-2025-0042 vs CVE-2024-12345, not Q2 2026") == [
        "MSA-2025-0042",
        "CVE-2024-12345",
    ]


def test_deterministic_point_ids():
    assert index_point_id("c1", "v1") == index_point_id("c1", "v1")
    assert index_point_id("c1", "v1") != index_point_id("c1", "v2")
    assert deterministic_uuid("a", 1) == deterministic_uuid("a", 1)


def _sp(cid, score):
    return ScoredPoint(chunk_id=cid, score=score, payload={})


def test_rrf_fusion_order():
    dense = [_sp("a", 0.9), _sp("b", 0.8), _sp("c", 0.7)]
    sparse = [_sp("c", 12.0), _sp("a", 9.0), _sp("d", 1.0)]
    fused = rrf(dense, sparse, k=60)
    ids = [c.chunk_id for c in fused]
    assert ids[0] == "a"  # rank 1 + rank 2 beats everything
    assert ids[1] == "c"  # rank 3 + rank 1
    assert set(ids) == {"a", "b", "c", "d"}
    a = fused[0]
    assert a.dense_rank == 1 and a.sparse_rank == 2 and a.dense_score == 0.9 and a.sparse_score == 9.0
    assert [c.rank for c in fused] == [1, 2, 3, 4]


def test_rrf_weights_shift_ranking():
    dense = [_sp("a", 1), _sp("b", 1)]
    sparse = [_sp("b", 1), _sp("a", 1)]
    assert rrf(dense, sparse, weights=(1.0, 2.0))[0].chunk_id == "b"
    assert rrf(dense, sparse, weights=(2.0, 1.0))[0].chunk_id == "a"


def test_dedupe_and_diversify():
    cands = [
        EvidenceCandidate(
            chunk_id="1", text="MFA is required for all accounts", version_id="v", locator={"page": 1}
        ),
        EvidenceCandidate(
            chunk_id="2", text="MFA is required for all accounts", version_id="v", locator={"page": 1}
        ),
        EvidenceCandidate(
            chunk_id="3", text="Passwords need 14 characters", version_id="v", locator={"page": 1}
        ),
        EvidenceCandidate(chunk_id="4", text="Incidents within 4 hours", version_id="v", locator={"page": 1}),
        EvidenceCandidate(
            chunk_id="5", text="Data classification levels", version_id="v", locator={"page": 2}
        ),
    ]
    d = dedupe(cands)
    assert [c.chunk_id for c in d] == ["1", "3", "4", "5"]
    assert [c.chunk_id for c in diversify(d, max_per_page=2)] == ["1", "3", "5", "4"]
