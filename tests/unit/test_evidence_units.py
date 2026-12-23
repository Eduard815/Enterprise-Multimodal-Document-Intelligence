"""Abstention, generator, citation verifier, contradiction detection, diff, signing, ACL rules."""

import difflib
import random
import time
import uuid

import pytest

from packages.citations.verifier import prune, verify
from packages.evidence.comparison import build_matrix, extract_values
from packages.evidence.diff import SectionText, _ratio_if_better, align, diff_documents
from packages.evidence.engine import EvidenceItem, EvidencePack, build_pack, decide_abstention
from packages.generation.base import Claim, GeneratedAnswer
from packages.generation.extractive import ExtractiveGenerator
from packages.normalization.model import DocumentElement, NormalizedDocument, NormalizedPage
from packages.query_intelligence.router import route
from packages.retrieval.models import EvidenceCandidate
from packages.security.authz import can_read, readable_subjects
from packages.storage import signing


def cand(text, rerank=0.9, page=1, etype="paragraph", cid="c1"):
    return EvidenceCandidate(
        chunk_id=cid,
        text=text,
        rerank_score=rerank,
        fusion_score=0.03,
        document_title="Policy",
        version_no=1,
        filename="p.pdf",
        locator={"page": page, "element_type": etype, "section_path": ["3. MFA"]},
    )


def test_abstention_rules():
    plan = route("Which MFA methods are accepted?")
    assert (
        decide_abstention(plan, [], min_rerank=0.2, min_coverage=0.3, reranked=True).reason == "no_candidates"
    )
    low = [cand("MFA methods accepted: FIDO2.", rerank=0.05)]
    assert (
        decide_abstention(plan, low, min_rerank=0.2, min_coverage=0.3, reranked=True).reason
        == "low_relevance"
    )
    off = [cand("The cafeteria opens at 8.")]
    assert (
        decide_abstention(plan, off, min_rerank=0.2, min_coverage=0.3, reranked=True).reason == "low_coverage"
    )
    ok = [cand("Accepted MFA methods are FIDO2 keys and passkeys.")]
    assert not decide_abstention(plan, ok, min_rerank=0.2, min_coverage=0.3, reranked=True).abstain


def test_required_period_must_be_grounded():
    plan = route("What was group revenue in Q3 2026?")
    cands = [
        cand("Group revenue reached EUR 539 million in Q2 2026."),
        cand("Q3 2026: EU data residency launch.", cid="c2"),
    ]
    d = decide_abstention(plan, cands, min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert d.abstain and d.reason.startswith("required_term_not_grounded")


def test_fiscal_year_label_is_grounded_by_the_year_written_in_filings():
    # 10-K filings never write "FY22": the column says 2022 (found on the real corpus)
    plan = route("What drove revenue change as of the FY22 for AMD?")
    passage = cand("AMD revenue increased in 2022 driven by higher sales of EPYC server processors.")
    d = decide_abstention(plan, [passage], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert not (d.reason or "").startswith("required_term_not_grounded")
    # a quarter still needs the quarter, never just the year
    q3 = route("What was AMD revenue in Q3 2022?")
    d = decide_abstention(q3, [passage], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert d.abstain and d.reason.startswith("required_term_not_grounded")
    ok = cand("AMD revenue in the third quarter of 2022 was $5.6 billion.")
    d = decide_abstention(q3, [ok], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert not (d.reason or "").startswith("required_term_not_grounded")


def test_fiscal_period_in_the_document_title_grounds_its_passages():
    # a 10-Q page says "three months ended June 30", the period is in the document's title
    plan = route("Which debt securities are registered under 3M's name as of Q2 of 2023?")
    page = cand(
        "Securities registered pursuant to Section 12(b) of the Act: 1.500% Notes due 2026 (MMM26). "
        "Name of each exchange on which registered: New York Stock Exchange."
    )
    page.document_title = "3M Form 10-Q Q2 2023"
    d = decide_abstention(plan, [page], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert not (d.reason or "").startswith("required_term_not_grounded")
    page.document_title = "3M Form 10-Q Q1 2023"  # a different quarter is still not enough
    d = decide_abstention(plan, [page], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert d.abstain and d.reason.startswith("required_term_not_grounded")


def test_a_period_in_the_title_grounds_a_passage_worded_differently_from_the_question():
    # analysts ask about "worst topline performance"; the earnings release says "decreased 44%"
    plan = route("Which region had the worst topline performance for MGM during FY2022?")
    page = cand("MGM China net revenues decreased 44% compared to the prior year.")
    page.document_title = "MGM Resorts Q4 and FY2022 Earnings Release"
    d = decide_abstention(plan, [page], min_rerank=0.1, min_coverage=0.0, reranked=True)
    assert not (d.reason or "").startswith("required_term_not_grounded")
    page.document_title = "MGM Resorts Q4 and FY2021 Earnings Release"  # another year: not grounded
    d = decide_abstention(plan, [page], min_rerank=0.1, min_coverage=0.0, reranked=True)
    assert d.abstain and d.reason.startswith("required_term_not_grounded")


def test_a_definition_in_the_question_still_grounds_the_period():
    # "Define X as ..." names the line items printed on the page; dropping it as an instruction
    # left only "unadjusted EBITDA less capex", words a cash flow statement never uses
    plan = route(
        "What is the FY2022 unadjusted EBITDA less capex for PepsiCo? Define unadjusted EBITDA as "
        "unadjusted operating income + depreciation and amortization [from cash flow statement]. "
        "Answer in USD millions."
    )
    page = cand(
        "Consolidated Statement of Cash Flows, fiscal 2022. Operating income 11,512. "
        "Depreciation and amortization 2,763. Capital spending (5,207)."
    )
    page.document_title = "PepsiCo 10-K 2022"
    d = decide_abstention(plan, [page], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert not (d.reason or "").startswith("required_term_not_grounded")


def test_a_year_named_in_the_question_must_be_in_the_evidence():
    q = "What share of higher-income seniors go online in the Pew July 18-September 30, {} tracking survey?"
    page = cand(
        "Higher-income seniors: 90% go online. Source: Pew Research Center's Internet Project "
        "July 18-September 30, 2013 tracking survey."
    )
    d = decide_abstention(route(q.format(2022)), [page], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert d.abstain and d.reason == "year_not_in_evidence:2022"
    d = decide_abstention(route(q.format(2013)), [page], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert not d.abstain
    # the year may come from the document's metadata instead of its text
    undated = cand("Higher-income seniors: 90% go online, says the Pew Internet Project tracking survey.")
    undated.effective_from = "2013-10-01"
    d = decide_abstention(route(q.format(2013)), [undated], min_rerank=0.1, min_coverage=0.2, reranked=True)
    assert not d.abstain


def test_years_in_a_format_example_are_not_required():
    plan = route(
        "What are the years specified in the pie chart of the document? "
        "Format all of the years in a list like ['2006', '2007', '2011']"
    )
    chart = cand("Pie chart: Year 1981-82: Cigarettes 86\nYear 2001-02: Cigarettes 65", etype="figure")
    d = decide_abstention(plan, [chart], min_rerank=0.1, min_coverage=0.34, reranked=True)
    assert not d.abstain, d.reason  # neither the example years nor "format ... list" are required


def test_trend_without_a_chart_is_not_a_visual_question():
    assert not route("Does 3M maintain a stable trend of dividend distribution?").requires_visual
    assert route("What trend does the active users chart show?").requires_visual


def test_table_cells_skip_spacer_columns():
    # SEC tables: label | $ | value | spacer | $ | value
    md = (
        "Balance sheet\n| (Millions) | | 2022 | | | 2021 |\n|---|---|---|---|---|---|\n"
        "| Customer deposits | $ | 110,239 | | $ | 84,382 |"
    )
    pack = build_pack("customer deposits", route("What were customer deposits?"), [cand(md, etype="table")])
    values = [c["value"] for c in pack.evidence[0].locator["cells"]]
    assert values == ["110,239", "84,382"]


def test_visual_question_without_figure_abstains():
    plan = route("What does the incidents chart show?")
    d = decide_abstention(
        plan,
        [cand("The incidents chart shows monthly incidents.")],
        min_rerank=0.1,
        min_coverage=0.2,
        reranked=True,
    )
    assert d.reason == "no_figure_evidence"


def _pack(*texts, question="q"):
    return EvidencePack(
        question=question,
        query_type="semantic_fact",
        evidence=[
            EvidenceItem(
                evidence_id=f"S{i}",
                chunk_id=f"c{i}",
                document="Policy",
                document_id="d",
                version_id="v",
                version_no=1,
                filename="p.pdf",
                page=1,
                text=t,
                scores={"rerank": 0.9},
            )
            for i, t in enumerate(texts, start=1)
        ],
    )


def test_extractive_generator_only_copies_evidence():
    pack = _pack(
        "Exceptions require CISO approval. They are valid for twelve months.",
        "MFA is required for all user accounts. Only FIDO2 security keys or passkeys are accepted.",
    )
    plan = route("Which MFA methods are accepted?")
    ans = ExtractiveGenerator().generate(pack, plan)
    assert not ans.abstained
    assert any("FIDO2" in c.text for c in ans.claims)
    for c in ans.claims:
        ev = pack.get(c.evidence_ids[0])
        assert c.text in ev.text  # verbatim, cited to its own passage


def test_citation_verifier_flags_unsupported_and_wrong_numbers():
    pack = _pack("Incidents must be reported within 4 hours of discovery.")
    ans = GeneratedAnswer(
        claims=[
            Claim(text="Incidents must be reported within 4 hours.", evidence_ids=["S1"]),
            Claim(text="Incidents must be reported within 48 hours.", evidence_ids=["S1"]),
            Claim(text="The CEO approves all exceptions personally.", evidence_ids=["S1"]),
            Claim(text="Reported within 4 hours.", evidence_ids=["S9"]),
        ]
    )
    rep = verify(ans, pack)
    assert [c.supported for c in rep.claims] == [True, False, False, False]
    assert rep.claims[1].reason.startswith("numbers_not_in_evidence")
    assert rep.invalid_ids == ["S9"] and rep.unsupported_rate == 0.75
    pruned = prune(ans, rep)
    assert [c.text for c in pruned.claims] == ["Incidents must be reported within 4 hours."]


def test_citation_verifier_compares_numbers_as_values():
    # cases found on the real corpus: formatting differs, the value does not
    pack = _pack(
        "Gross margin was 21.6 in fiscal 2021. Total revenues $ 66,608 million. Dated June 27,1986.",
        question="What was the gross margin in FY2021?",
    )
    ans = GeneratedAnswer(
        claims=[
            Claim(text="Gross margin in FY2021 was 21.6%.", evidence_ids=["S1"]),
            Claim(text="Total revenues were $66,608 million.", evidence_ids=["S1"]),
            Claim(text="The document is dated June 27, 1986.", evidence_ids=["S1"]),
            Claim(text="Gross margin in FY2021 was 21.9%.", evidence_ids=["S1"]),
        ]
    )
    rep = verify(ans, pack)
    assert [c.supported for c in rep.claims] == [True, True, True, False]
    assert rep.claims[3].reason == "numbers_not_in_evidence:['21.9']"


def test_citation_verifier_allows_numbers_restated_from_the_question():
    pack = _pack(
        "Operating margin reached 24.1 percent of net sales.",
        question="Was the operating margin above 20% of net sales?",
    )
    ans = GeneratedAnswer(
        claims=[
            Claim(
                text="Yes, operating margin was above 20%: it reached 24.1% of net sales.",
                evidence_ids=["S1"],
            )
        ]
    )
    assert verify(ans, pack).claims[0].supported


def test_citation_verifier_accepts_values_computed_from_confirmed_numbers():
    pack = _pack(
        "Commercial Airplanes revenues 25,867. Total revenues 66,608.",
        question="What share of Boeing total revenues came from Commercial Airplanes?",
    )
    ans = GeneratedAnswer(
        claims=[
            Claim(
                text="Commercial Airplanes revenues were 25,867 of total revenues of 66,608.",
                evidence_ids=["S1"],
            ),
            Claim(text="Commercial Airplanes were 38.8% of Boeing total revenues.", evidence_ids=["S1"]),
            Claim(text="Commercial Airplanes were 41.2% of Boeing total revenues.", evidence_ids=["S1"]),
        ]
    )
    rep = verify(ans, pack)
    assert [c.supported for c in rep.claims] == [True, True, False]
    assert rep.claims[1].verification == "computed" and rep.claims[0].verification == "lexical"
    # operands the evidence does not confirm cannot justify a computed value
    alone = GeneratedAnswer(
        claims=[
            Claim(text="Commercial Airplanes revenues were 25,867 of 70,000 total.", evidence_ids=["S1"]),
            Claim(text="Commercial Airplanes were 36.95% of Boeing total revenues.", evidence_ids=["S1"]),
        ]
    )
    assert not any(c.supported for c in verify(alone, pack).claims)


def test_citation_verifier_judges_claims_on_words_not_copied_from_the_question():
    pack = _pack(
        "Case study: Discrimination in the Workplace Continues.",
        question="What is the title of the case study given under Unit 8 on workplace discrimination?",
    )
    restated = Claim(
        text="The case study given under Unit 8 is titled Discrimination in the Workplace Continues.",
        evidence_ids=["S1"],
    )
    invented = Claim(
        text="The case study given under Unit 8 is titled Hiring Bias Persists Everywhere.",
        evidence_ids=["S1"],
    )
    rep = verify(GeneratedAnswer(claims=[restated, invented]), pack)
    assert [c.supported for c in rep.claims] == [True, False]


def test_contradiction_matrix_flags_potential_conflict():
    assert [v.normalized for v in extract_values("within 24 hours or 3 business days")] == [24.0, 72.0]
    items = [
        EvidenceItem(
            evidence_id="S1",
            chunk_id="a",
            document="MSA",
            document_id="1",
            version_id="1",
            version_no=1,
            filename="m.pdf",
            text="The Supplier shall notify the Customer of any security incident within 24 hours.",
            scope="MSA",
        ),
        EvidenceItem(
            evidence_id="S2",
            chunk_id="b",
            document="SLA",
            document_id="2",
            version_id="2",
            version_no=1,
            filename="s.pdf",
            text="Nimbus will notify the Customer of security incidents within 72 hours.",
            scope="SLA",
        ),
    ]
    row = build_matrix("incident notification", items)
    assert row.status == "potential_conflict"
    assert row.sources["MSA"].value == "24 hours" and row.sources["SLA"].evidence == "S2"
    items[1].text = "Nimbus will notify the Customer of security incidents within 1 day."
    assert build_matrix("incident notification", items).status == "consistent"


def _nd(paragraphs):
    els = [
        DocumentElement(
            element_id=f"e{i}", type="paragraph", text=t, section_path=[s], bbox=[0.1, 0.1, 0.9, 0.2]
        )
        for i, (s, t) in enumerate(paragraphs)
    ]
    return NormalizedDocument(
        document_id=uuid.uuid4(),
        version_id=uuid.uuid4(),
        title="P",
        pages=[NormalizedPage(page_no=1, width=1, height=1, elements=els)],
    )


def test_document_diff_added_removed_modified():
    a = _nd(
        [
            ("3.2 MFA", "MFA is required for administrators. SMS codes are accepted."),
            ("5. Old", "This section is gone."),
        ]
    )
    b = _nd(
        [
            ("3.2 Multi-factor", "MFA is required for all user accounts. SMS codes are accepted."),
            ("6. New", "Brand new rule."),
        ]
    )
    diff = diff_documents(a, b)
    kinds = {(c.type, c.before or c.after) for c in diff.changes}
    assert ("modified", "MFA is required for administrators.") in kinds
    assert ("removed", "This section is gone.") in kinds and ("added", "Brand new rule.") in kinds
    assert diff.counts() == {"added": 1, "removed": 1, "modified": 1}


def test_ratio_if_better_skips_only_hopeless_candidates():
    text = "Passwords must have at least 8 characters."
    for other in (text, "Passwords must have at least 15 characters.", "Visitors sign in at the desk.", ""):
        sm = difflib.SequenceMatcher(None, text, other)
        full = sm.ratio()
        assert _ratio_if_better(sm, 0.0, 0.0) == full
        assert (_ratio_if_better(sm, 0.0, 0.5) >= 0.5) == (full >= 0.5)
    much_longer = difflib.SequenceMatcher(None, text, text * 20)
    assert much_longer.ratio() > 0 and _ratio_if_better(much_longer, 0.0, 0.75) == 0.0


def _full_comparison(old, new):
    """Section matching written plainly: every pair of texts is compared in full."""

    def ratio(x, y):
        return difflib.SequenceMatcher(None, x, y).ratio()

    pairs, used = [], set()
    for key, sec in old.items():
        best, score = (key, 1.0) if key in new else (None, 0.0)
        for other, candidate in new.items():
            if key in new or other in used:
                continue
            same_number = sec.title.split(".")[0] == candidate.title.split(".")[0]
            r = max(
                ratio(key, other),
                0.8 if same_number else 0.0,
                ratio(sec.sentences[0][0], candidate.sentences[0][0]),
            )
            if r > score:
                best, score = other, r
        if score < 0.75:
            best = None
        pairs.append((key, best))
        used.add(best)
    return pairs + [(None, k) for k in new if k not in used]


def test_section_matching_equals_the_full_comparison():
    vocabulary = "access audit backup data key log network password report review server token user vendor"
    words = vocabulary.split()
    for seed in range(20):
        rng = random.Random(seed)
        old, new = {}, {}
        for i in range(10):
            body = rng.choices(words, k=rng.randint(3, 60))
            edited = [rng.choice(words) if rng.random() < 0.15 else w for w in body]
            title = f"{i}. {' '.join(rng.sample(words, 2))}"
            renamed = (
                title if rng.random() < 0.2 else f"{rng.randint(0, 15)}. {' '.join(rng.sample(words, 2))}"
            )
            for doc, name, text in ((old, title, body), (new, renamed, edited)):
                key = name.split(". ")[1]
                doc[key] = SectionText(key=key, title=name, sentences=[(" ".join(text), 1, None)])
        got = [(x.key if x else None, y.key if y else None) for x, y in align(old, new)]
        assert got == _full_comparison(old, new)


def test_signed_tokens_expire_and_resist_tampering(monkeypatch):
    tok = signing.sign("s3cret", {"k": "tenants/t/x.pdf"}, ttl_seconds=60)
    assert signing.verify("s3cret", tok)["k"] == "tenants/t/x.pdf"
    with pytest.raises(signing.SignatureError):
        signing.verify("other", tok)
    body, sig = tok.split(".")
    with pytest.raises(signing.SignatureError):
        signing.verify("s3cret", body[:-2] + "AA." + sig)
    monkeypatch.setattr(time, "time", lambda: 10**12)
    with pytest.raises(signing.SignatureError, match="expired"):
        signing.verify("s3cret", tok)


class _Acl:
    def __init__(self, doc, ver, st, sid, perm="read"):
        self.document_id, self.version_id, self.subject_type, self.subject_id, self.permission = (
            doc,
            ver,
            st,
            sid,
            perm,
        )


def test_acl_semantics_version_override_and_deny_wins():
    d, v1, v2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    rows = [
        _Acl(d, None, "tenant", "*"),
        _Acl(d, v2, "role", "hr"),
        _Acl(d, None, "user", "u-banned", "deny"),
    ]
    g1, n1 = readable_subjects(rows, d, v1)
    g2, n2 = readable_subjects(rows, d, v2)
    assert can_read(["tenant:*", "role:viewer"], g1, n1)
    assert not can_read(["tenant:*", "role:viewer"], g2, n2)  # version-level grant replaces doc-level grant
    assert can_read(["tenant:*", "role:hr"], g2, n2)
    assert not can_read(["tenant:*", "user:u-banned"], g1, n1)  # explicit deny wins
    assert not can_read(["role:finance"], set(), set())  # default deny


def test_build_pack_assigns_evidence_ids_and_cells():
    md = "Table 1: Revenue\n| Region | Q2 2026 |\n|---|---|\n| APAC | 141 |"
    c = cand(md, etype="table")
    pack = build_pack("APAC revenue Q2 2026?", route("What was APAC revenue in Q2 2026?"), [c])
    assert pack.evidence[0].evidence_id == "S1" and pack.evidence[0].support_type == "table"
    assert pack.evidence[0].locator["cells"][0]["value"] == "141"


def test_citation_verifier_reads_short_year_ranges():
    # a pie chart labelled "Year 1981-82" supports the year 1982 asked for as a list
    pack = _pack("Year 1981-82: Cigarettes 86. Year 2001-02 (EST): Cigarettes 20.", question="Which years?")
    ans = GeneratedAnswer(claims=[Claim(text="['1981', '1982', '2001', '2002']", evidence_ids=["S1"])])
    assert verify(ans, pack).claims[0].supported
    ans = GeneratedAnswer(claims=[Claim(text="['1981', '1983']", evidence_ids=["S1"])])
    assert not verify(ans, pack).claims[0].supported


def test_citation_verifier_ignores_ranking_and_document_pointer_words():
    # found on the real corpus: correct answers were pruned because "highest" or "on the cover
    # page" can never be in the evidence; the names and numbers still must be
    pack = _pack(
        "Data Center net revenue of $6 billion in 2022 increased by 64%. Gaming net revenue increased 21%.",
        question="In which AMD reporting segment did sales proportionally increase the most?",
    )
    ok = Claim(
        text="The Data Center segment had the highest proportional sales increase, 64%.", evidence_ids=["S1"]
    )
    wrong_number = Claim(
        text="The Gaming segment had the highest proportional increase, 64%.", evidence_ids=["S1"]
    )
    wrong_name = Claim(
        text="The Networking segment had the highest proportional increase.", evidence_ids=["S1"]
    )
    rep = verify(GeneratedAnswer(claims=[ok, wrong_number, wrong_name]), pack)
    assert [c.supported for c in rep.claims] == [True, False, False]
    court = _pack(
        "Superior Court (Class Action), Province of Quebec", question="What court is noted on the cover page?"
    )
    good = Claim(text="The court noted on the cover page is the Superior Court.", evidence_ids=["S1"])
    bad = Claim(text="The court noted on the cover page is the Supreme Court.", evidence_ids=["S1"])
    assert [c.supported for c in verify(GeneratedAnswer(claims=[good, bad]), court).claims] == [True, False]


def test_a_page_the_question_points_at_counts_as_relevant():
    plan = route("What is the name of the governor as mentioned on the first page of the document?")
    assert plan.target_pages == [1]
    cover = cand(
        "Florida Department of Health / Strategic Plan / Rick Scott / GOVERNOR", rerank=0.005, page=1
    )
    d = decide_abstention(plan, [cover], min_rerank=0.2, min_coverage=0.34, reranked=True)
    assert not d.abstain
    other = cand(
        "Florida Department of Health / Strategic Plan / Rick Scott / GOVERNOR", rerank=0.005, page=9
    )
    d = decide_abstention(plan, [other], min_rerank=0.2, min_coverage=0.34, reranked=True)
    assert d.abstain and d.reason == "low_relevance"


def test_a_relevant_cross_encoder_score_overrides_lexical_coverage():
    plan = route("Which region had the worst topline performance?")
    page = cand("MGM China net revenues decreased 44% compared to the prior year.", rerank=0.36)
    d = decide_abstention(plan, [page], min_rerank=0.2, min_coverage=0.34, reranked=True)
    assert d.abstain and d.reason == "low_coverage"  # a lexical reranker score proves nothing more
    d = decide_abstention(
        plan, [page], min_rerank=0.2, min_coverage=0.34, reranked=True, semantic_rerank=True
    )
    assert not d.abstain


def test_a_claim_read_from_a_scanned_page_is_checked_against_that_page():
    # the model saw the whole scanned page as an image; the passage that brought the page in was
    # only its letterhead, so the claim is checked against the page's OCR text
    pack = _pack(
        "PRENTICE HALL CORPORATE SERVICES. Notice of service of process.",
        question="Which documents were served?",
    )
    claim = Claim(
        text="The documents served were a Citation and First Original Petition.", evidence_ids=["S1"]
    )
    page = "NOTICE OF SERVICE OF PROCESS ... Summons Complaint CITATION AND FIRST ORIGINAL PETITION X Other"
    assert not verify(GeneratedAnswer(claims=[claim]), pack).claims[0].supported
    assert verify(GeneratedAnswer(claims=[claim]), pack, page_texts={"S1": page}).claims[0].supported
    other = Claim(text="The documents served were a subpoena and a garnishment order.", evidence_ids=["S1"])
    assert not verify(GeneratedAnswer(claims=[other]), pack, page_texts={"S1": page}).claims[0].supported


def test_a_number_the_claim_adds_counts_as_its_new_content():
    # demo q_007: "minimum" and "length" restate the question, "at least 14 characters" is the answer
    pack = _pack(
        "Passwords must contain at least 14 characters. Long passphrases are encouraged.",
        question="What is the minimum length for passphrases now?",
    )
    ok = Claim(text="The minimum length for passphrases is 14 characters.", evidence_ids=["S1"])
    wrong = Claim(text="The minimum length for passphrases is 12 characters.", evidence_ids=["S1"])
    rep = verify(GeneratedAnswer(claims=[ok, wrong]), pack)
    assert [c.supported for c in rep.claims] == [True, False]
