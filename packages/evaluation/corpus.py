"""Deterministic demo corpus (mixed: native PDFs, scanned PDF, DOCX, PPTX with a native
chart, PNG photo, a second tenant). Every fact used by the golden dataset is placed on a
known page so ground truth is exact. Generated on demand (benchmark runner, `python -m scripts.seed_demo`), not committed."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

W, H = 595, 842
MARGIN = 56


@dataclass
class CorpusDoc:
    key: str
    file: str
    title: str
    tenant: str
    uploader: str
    acl: list[str]
    effective_from: str
    family: str  # documents with the same family become versions of one document
    version_no: int = 1
    doc_type: str | None = None
    notes: str = ""
    pages: dict[str, int] = field(default_factory=dict)  # fact -> page (documentation)


# --------------------------------------------------------------------------- PDF layout helpers
class PdfWriter:
    def __init__(self, title: str, header: str):
        self.doc = pymupdf.open()
        self.title = title
        self.header = header
        self.page: Any = None
        self.y = 0.0

    def new_page(self):
        self.page = self.doc.new_page(width=W, height=H)
        self.y = MARGIN + 20
        return self.page

    def _text(self, text: str, size: float, font: str = "helv", gap: float = 6.0, indent: float = 0.0):
        rect = pymupdf.Rect(MARGIN + indent, self.y, W - MARGIN, self.y + 600)
        rc = self.page.insert_textbox(rect, text, fontsize=size, fontname=font, align=0)
        used = 600 - rc if rc >= 0 else 600
        self.y += used + gap

    def h1(self, text: str):
        self._text(text, 18, "hebo", 10)

    def h2(self, text: str):
        self.y += 4
        self._text(text, 13.5, "hebo", 6)

    def h3(self, text: str):
        self._text(text, 11.5, "hebo", 4)

    def p(self, text: str):
        self._text(text, 10, "helv", 7)

    def bullet(self, text: str):
        self._text(f"• {text}", 10, "helv", 3, indent=10)

    def caption(self, text: str):
        self._text(text, 9, "heit", 8)

    def table(self, headers: list[str], rows: list[list[str]], col_w: list[float] | None = None):
        cols = len(headers)
        col_w = col_w or [(W - 2 * MARGIN) / cols] * cols
        row_h = 20.0
        x0, y0 = MARGIN, self.y
        all_rows = [headers, *rows]
        for r, row in enumerate(all_rows):
            x: float = x0
            for cidx, cell in enumerate(row):
                rect = pymupdf.Rect(x, y0 + r * row_h, x + col_w[cidx], y0 + (r + 1) * row_h)
                self.page.draw_rect(rect, color=(0, 0, 0), width=0.7)
                inner = pymupdf.Rect(rect.x0 + 4, rect.y0 + 4, rect.x1 - 4, rect.y1)
                self.page.insert_textbox(inner, cell, fontsize=9.5, fontname="hebo" if r == 0 else "helv")
                x += col_w[cidx]
        self.y = y0 + len(all_rows) * row_h + 8

    def image(self, png: bytes, height: float = 230):
        rect = pymupdf.Rect(MARGIN + 30, self.y, W - MARGIN - 30, self.y + height)
        self.page.insert_image(rect, stream=png)
        self.y += height + 6

    def finish(self) -> bytes:
        n = len(self.doc)
        for i, page in enumerate(self.doc, start=1):
            page.insert_text((MARGIN, 30), self.header, fontsize=8, fontname="helv", color=(0.4, 0.4, 0.4))
            page.insert_text(
                (W - MARGIN - 60, H - 24),
                f"Page {i} of {n}",
                fontsize=8,
                fontname="helv",
                color=(0.4, 0.4, 0.4),
            )
        self.doc.set_metadata(
            {
                "title": self.title,
                "author": "Demo corpus generator",
                "creationDate": "D:20260101000000",
                "modDate": "D:20260101000000",
            }
        )
        return self.doc.tobytes(garbage=3, deflate=True)


def bar_chart_png(title: str, labels: list[str], series: dict[str, list[float]], kind: str = "bar") -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (900, 480), "white")
    d = ImageDraw.Draw(img)
    d.text((20, 10), title, fill="black")
    x0, y0, x1, y1 = 70, 50, 870, 430
    d.line([(x0, y0), (x0, y1), (x1, y1)], fill="black", width=2)
    vmax = max(max(v) for v in series.values()) * 1.15
    colors = ["#2b6cb0", "#dd6b20", "#38a169", "#805ad5"]
    n = len(labels)
    group_w = (x1 - x0) / n
    for si, (name, vals) in enumerate(series.items()):
        pts = []
        for i, v in enumerate(vals):
            h = (v / vmax) * (y1 - y0)
            if kind == "bar":
                bw = group_w / (len(series) + 1)
                bx = x0 + i * group_w + (si + 0.5) * bw
                d.rectangle([bx, y1 - h, bx + bw * 0.9, y1], fill=colors[si % 4])
            else:
                pts.append((x0 + (i + 0.5) * group_w, y1 - h))
        if kind == "line":
            d.line(pts, fill=colors[si % 4], width=4)
            for p in pts:
                d.ellipse([p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6], fill=colors[si % 4])
        d.rectangle([700, 60 + si * 22, 714, 74 + si * 22], fill=colors[si % 4])
        d.text((720, 60 + si * 22), name, fill="black")
    for i, lab in enumerate(labels):
        d.text((x0 + i * group_w + group_w / 2 - 15, y1 + 10), lab, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def rasterize(pdf_bytes: bytes, dpi: int = 150, skew: float = 0.6) -> bytes:
    """Turn a text PDF into an image-only 'scanned' PDF (slight skew + grey background)."""
    from PIL import Image, ImageFilter

    src = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        img = img.rotate(skew, expand=False, fillcolor=(245, 245, 240)).filter(ImageFilter.GaussianBlur(0.4))
        buf = io.BytesIO()
        img.convert("L").save(buf, format="PNG")
        p = out.new_page(width=page.rect.width, height=page.rect.height)
        p.insert_image(p.rect, stream=buf.getvalue())
    return out.tobytes(deflate=True)


# --------------------------------------------------------------------------- documents
def security_policy(version: int) -> bytes:
    year = {1: 2024, 2: 2025, 3: 2026}[version]
    w = PdfWriter(
        f"Information Security Policy {year}",
        f"Acme Corp | Information Security Policy | SEC-POL-014 v{version}",
    )
    w.new_page()
    w.h1(f"Information Security Policy (SEC-POL-014, version {version})")
    w.p(
        f"Effective date: 1 January {year}. Owner: Chief Information Security Officer. Classification: Internal."
    )
    w.h2("1. Purpose")
    w.p(
        "This policy defines the minimum security controls that protect Acme Corp information assets, employees and customers. "
        "It applies the principle of least privilege and defence in depth across all business units."
    )
    w.h2("2. Scope")
    w.p(
        "The policy covers all employees, contractors and third parties who access Acme Corp systems, networks or data, "
        "including cloud services operated on behalf of Acme Corp."
    )
    w.new_page()
    w.h2("3. Access Control")
    w.h3("3.1 Passwords")
    pw = {
        1: "Passwords must contain at least 8 characters and must be changed every 90 days.",
        2: "Passwords must contain at least 12 characters and must be changed every 180 days.",
        3: "Passwords must contain at least 14 characters. Periodic forced rotation is no longer required; long passphrases are encouraged.",
    }[version]
    w.p(pw)
    w.h3("3.2 Multi-factor Authentication")
    mfa = {
        1: "Multi-factor authentication (MFA) is recommended for remote access to corporate systems. MFA is optional for office network logins.",
        2: "Multi-factor authentication (MFA) is required for all administrator accounts and for any remote access. "
        "SMS one-time codes and authenticator apps are accepted as a second factor.",
        3: "Multi-factor authentication (MFA) is required for all user accounts without exception. Only phishing-resistant "
        "authenticators such as FIDO2 security keys or platform passkeys are accepted. SMS and voice one-time codes are no longer permitted.",
    }[version]
    w.p(mfa)
    w.h3("3.3 Access Reviews")
    w.p(
        {
            1: "Access rights are reviewed annually by line managers.",
            2: "Access rights are reviewed every six months by line managers.",
            3: "Privileged access rights are reviewed quarterly; standard access rights are reviewed every six months.",
        }[version]
    )
    w.new_page()
    w.h2("4. Incident Management")
    w.h3("4.1 Internal Reporting")
    rep = {
        1: "Employees must report suspected security incidents to the Security Operations Center (SOC) within 48 hours of discovery.",
        2: "Employees must report suspected security incidents to the Security Operations Center (SOC) within 24 hours of discovery.",
        3: "Employees must report suspected security incidents to the Security Operations Center (SOC) within 4 hours of discovery.",
    }[version]
    w.p(rep)
    w.h3("4.2 Severity Levels")
    w.p(
        "Incidents are classified as Low, Medium, High or Critical. Critical incidents trigger the crisis management procedure and executive notification."
    )
    w.h2("5. Data Classification")
    w.p(
        "Information is classified as Public, Internal, Confidential or Restricted. Restricted data must be encrypted at rest and in transit."
    )
    w.h2("6. Exceptions")
    w.p(
        "Exceptions to this policy require written approval from the CISO and are valid for a maximum of twelve months."
    )
    return w.finish()


def msa() -> bytes:
    w = PdfWriter(
        "Master Services Agreement Acme - Nimbus Cloud",
        "Master Services Agreement MSA-2025-0042 | Confidential",
    )
    w.new_page()
    w.h1("Master Services Agreement")
    w.p(
        "Agreement reference: MSA-2025-0042. This Master Services Agreement is entered into between Acme Corp (the Customer) "
        "and Nimbus Cloud Ltd (the Supplier) on 15 March 2025."
    )
    w.h2("1. Definitions")
    w.p(
        "Security Incident means any unauthorised access to, or disclosure, alteration or loss of, Customer Data processed by the Supplier."
    )
    w.h2("2. Term")
    w.p(
        "The Agreement starts on 1 April 2025 and continues for an initial term of thirty-six (36) months, renewing automatically for twelve-month periods."
    )
    w.new_page()
    w.h2("8. Information Security")
    w.h3("8.1 Security Controls")
    w.p(
        "The Supplier shall maintain an information security programme aligned with ISO/IEC 27001 and shall undergo an independent audit every year."
    )
    w.h3("8.2 Security Incident Notification")
    w.p(
        "The Supplier shall notify the Customer of any Security Incident affecting Customer Data without undue delay and in any event "
        "within 24 hours of becoming aware of it."
    )
    w.h2("9. Limitation of Liability")
    w.p(
        "Each party's aggregate liability under this Agreement is limited to EUR 2,000,000, except for breaches of confidentiality and data protection obligations."
    )
    w.new_page()
    w.h2("12. Governing Law")
    w.p(
        "This Agreement is governed by the laws of Ireland and the parties submit to the exclusive jurisdiction of the courts of Dublin."
    )
    return w.finish()


def sla() -> bytes:
    w = PdfWriter(
        "Nimbus Cloud Service Level Agreement", "Nimbus Cloud | Service Level Agreement SLA-NIM-2025-07"
    )
    w.new_page()
    w.h1("Service Level Agreement - Nimbus Cloud Platform")
    w.p(
        "Document ID: SLA-NIM-2025-07. This Service Level Agreement applies to the Nimbus Cloud Platform services provided to Acme Corp."
    )
    w.h2("1. Service Description")
    w.p(
        "Nimbus provides managed compute, object storage and managed PostgreSQL databases in the EU (Frankfurt) region."
    )
    w.h2("2. Availability Commitment")
    w.p(
        "Nimbus commits to a monthly availability of 99.9% for each production service, measured at the service endpoint."
    )
    w.new_page()
    w.h2("3. Service Credits")
    w.p(
        "If monthly availability falls below the commitment, the Customer is entitled to the service credits in Table 1."
    )
    w.table(
        ["Monthly Uptime", "Service Credit"],
        [["99.0% - 99.9%", "10%"], ["95.0% - 99.0%", "25%"], ["Below 95.0%", "50%"]],
        [240, 243],
    )
    w.caption("Table 1: Service credits as a percentage of the monthly fee")
    w.h2("4. Support")
    w.p("Priority 1 tickets receive a first response within 30 minutes, 24 hours a day, 7 days a week.")
    w.new_page()
    w.h2("6. Security")
    w.h3("6.1 Incident Notification")
    w.p(
        "Nimbus will notify the Customer of security incidents affecting customer data within 72 hours of confirming the incident."
    )
    w.h3("6.2 Penetration Testing")
    w.p("Customers may perform penetration tests after giving Nimbus ten business days of written notice.")
    return w.finish()


def finance_report() -> bytes:
    w = PdfWriter("Q2 2026 Financial Report", "Acme Corp | Q2 2026 Financial Report | Restricted - Finance")
    w.new_page()
    w.h1("Q2 2026 Financial Report")
    w.h2("Executive Summary")
    w.p(
        "Group revenue reached EUR 539 million in Q2 2026, an increase of 18.5% compared with Q1 2026. Growth was driven mainly by EMEA, "
        "where new enterprise contracts were signed. Operating margin improved to 14.2%."
    )
    w.new_page()
    w.h2("Revenue by Region")
    w.p("Table 1 shows revenue per region for the first two quarters of 2026 in EUR million.")
    w.table(
        ["Region", "Q1 2026", "Q2 2026"],
        [["EMEA", "120", "170"], ["APAC", "130", "141"], ["Americas", "205", "228"]],
        [183, 150, 150],
    )
    w.caption("Table 1: Revenue by region (EUR million)")
    w.new_page()
    w.h2("Outlook")
    png = bar_chart_png(
        "Revenue by region (EUR million)",
        ["Q1 2026", "Q2 2026"],
        {"EMEA": [120, 170], "APAC": [130, 141], "Americas": [205, 228]},
    )
    w.image(png)
    w.caption("Figure 1: Quarterly revenue by region, Q1-Q2 2026 (EUR million)")
    w.p(
        "The board approved a budget of EUR 45 million for Project Falcon, the planned acquisition of a data analytics start-up, to close in Q4 2026."
    )
    return w.finish()


def soc_report() -> bytes:
    w = PdfWriter(
        "Security Operations Monthly Report June 2026", "Acme Corp | Security Operations Report | June 2026"
    )
    w.new_page()
    w.h1("Security Operations Monthly Report - June 2026")
    w.p(
        "This report summarises the activity of the Security Operations Center during the first half of 2026. "
        "The mean time to detect incidents was 3.1 hours and the mean time to contain was 9.4 hours."
    )
    w.new_page()
    w.h2("Phishing Activity")
    w.p("Phishing remains the most frequent initial attack vector. The monthly distribution is shown below.")
    png = bar_chart_png(
        "Phishing incidents per month",
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun"],
        {"Phishing incidents": [14, 19, 23, 31, 38, 47]},
        kind="line",
    )
    w.image(png)
    w.caption("Figure 1: Reported phishing incidents per month, January-June 2026")
    return w.finish()


def dc_access_scan() -> bytes:
    w = PdfWriter("Data Center Physical Access Procedure", "Acme Corp | Facilities | Scanned copy")
    w.new_page()
    w.h1("Data Center Physical Access Procedure")
    w.p("Procedure code: DC-ACC-77. Approved by Facilities Management on 3 February 2026.")
    w.h2("1. Visitor Access")
    w.p(
        "All visitors must be escorted at all times by an authorised employee. Visitors must present a government issued photo ID at the reception desk."
    )
    w.h2("2. Visitor Logs")
    w.p(
        "Visitor logs must be retained for 18 months and reviewed monthly by the facilities security officer."
    )
    w.h2("3. Badges")
    w.p(
        "Lost access badges must be reported to the security desk within 1 hour so that they can be deactivated."
    )
    return rasterize(w.finish())


def globex_merger() -> bytes:
    w = PdfWriter("Globex Project Neptune", "Globex Inc | Strictly Confidential")
    w.new_page()
    w.h1("Project Neptune - Acquisition Plan")
    w.p(
        "Globex plans to acquire Initech for USD 300 million in Q4 2026. The transaction is code-named Project Neptune."
    )
    w.h2("Security Requirements")
    w.p(
        "Multi-factor authentication is required for every employee who accesses the Project Neptune data room."
    )
    return w.finish()


def remote_work_docx(version: int) -> bytes:
    import docx

    d = docx.Document()
    d.core_properties.title = "Remote Work Guidelines"
    d.add_heading(f"Remote Work Guidelines (HR-RW-03, version {version})", level=1)
    d.add_paragraph(
        f"Effective from {'1 March 2025' if version == 1 else '1 February 2026'}. Owner: Human Resources."
    )
    d.add_heading("Eligibility", level=2)
    days = "2 days" if version == 1 else "3 days"
    d.add_paragraph(
        f"Employees may work remotely up to {days} per week with the approval of their line manager."
    )
    d.add_heading("Equipment and Allowances", level=2)
    d.add_paragraph("The company provides the following allowances for home working:")
    t = d.add_table(rows=1, cols=2)
    t.style = "Table Grid"
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Item", "Allowance"
    for item, val in (
        [("Home office stipend", "EUR 300 per year"), ("Monitor", "1 per employee")]
        if version == 1
        else [
            ("Home office stipend", "EUR 500 per year"),
            ("Monitor", "2 per employee"),
            ("Internet", "EUR 25 per month"),
        ]
    ):
        row = t.add_row()
        row.cells[0].text, row.cells[1].text = item, val
    d.add_heading("Security While Working Remotely", level=2)
    d.add_paragraph(
        "Company devices must use the corporate VPN when connecting from public networks.",
        style="List Bullet",
    )
    d.add_paragraph("Screens must be locked whenever the device is left unattended.", style="List Bullet")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def roadmap_pptx() -> bytes:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    prs = Presentation()
    prs.core_properties.title = "Product Roadmap 2026"
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Product Roadmap 2026"
    s.placeholders[1].text = "Evidence Platform team - internal planning deck"
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Milestones"
    body = s.placeholders[1].text_frame
    body.text = "Q2 2026: General availability of the PDF Evidence Viewer"
    for line in (
        "Q3 2026: EU data residency for all customer data",
        "Q4 2026: Contract comparison and conflict detection",
    ):
        body.add_paragraph().text = line
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Adoption"
    cd = CategoryChartData()
    cd.categories = ["Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026"]
    cd.add_series("Active users (thousands)", (40, 55, 72, 90))
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(1), Inches(1.6), Inches(8), Inches(4.5), cd)
    gf.chart.has_title = True
    gf.chart.chart_title.text_frame.text = "Active users per quarter (thousands)"
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Team"
    tbl = s.shapes.add_table(4, 2, Inches(1.5), Inches(1.8), Inches(6), Inches(2)).table
    for r, (a, b) in enumerate(
        [("Team", "Headcount"), ("Retrieval", "6"), ("Document Understanding", "5"), ("Platform", "4")]
    ):
        tbl.cell(r, 0).text, tbl.cell(r, 1).text = a, b
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def parking_png() -> bytes:
    w = PdfWriter("Parking notice", "")
    w.new_page()
    w.h1("Visitor Parking Notice")
    w.p("Visitor parking spaces are located on level B2 of the north garage.")
    w.p("Spaces must be reserved at least 24 hours in advance through the reception desk.")
    pix = w.doc[0].get_pixmap(dpi=110, clip=pymupdf.Rect(0, 0, W, 260))
    return pix.tobytes("png")


DOCS: list[tuple[CorpusDoc, Callable[[], bytes]]] = [
    (
        CorpusDoc(
            "sec_policy_v1",
            "Security_Policy_2024.pdf",
            "Information Security Policy",
            "acme",
            "alice@acme.test",
            ["tenant:*"],
            "2024-01-01",
            "sec_policy",
            1,
            "policy",
        ),
        lambda: security_policy(1),
    ),
    (
        CorpusDoc(
            "sec_policy_v2",
            "Security_Policy_2025.pdf",
            "Information Security Policy",
            "acme",
            "alice@acme.test",
            [],
            "2025-01-01",
            "sec_policy",
            2,
            "policy",
        ),
        lambda: security_policy(2),
    ),
    (
        CorpusDoc(
            "sec_policy_v3",
            "Security_Policy_2026.pdf",
            "Information Security Policy",
            "acme",
            "alice@acme.test",
            [],
            "2026-01-01",
            "sec_policy",
            3,
            "policy",
        ),
        lambda: security_policy(3),
    ),
    (
        CorpusDoc(
            "msa_nimbus",
            "MSA_Nimbus_Cloud.pdf",
            "Master Services Agreement - Nimbus Cloud",
            "acme",
            "alice@acme.test",
            ["group:legal", "role:security"],
            "2025-04-01",
            "msa_nimbus",
            1,
            "contract",
        ),
        msa,
    ),
    (
        CorpusDoc(
            "sla_nimbus",
            "SLA_Nimbus_Cloud.pdf",
            "Nimbus Cloud Service Level Agreement",
            "acme",
            "alice@acme.test",
            ["tenant:*"],
            "2025-04-01",
            "sla_nimbus",
            1,
            "contract",
        ),
        sla,
    ),
    (
        CorpusDoc(
            "fin_q2_2026",
            "Financial_Report_Q2_2026.pdf",
            "Q2 2026 Financial Report",
            "acme",
            "fiona@acme.test",
            ["role:finance"],
            "2026-07-15",
            "fin_q2_2026",
            1,
            "report",
        ),
        finance_report,
    ),
    (
        CorpusDoc(
            "soc_report",
            "SOC_Report_June_2026.pdf",
            "Security Operations Monthly Report June 2026",
            "acme",
            "sam@acme.test",
            ["tenant:*"],
            "2026-07-01",
            "soc_report",
            1,
            "report",
        ),
        soc_report,
    ),
    (
        CorpusDoc(
            "dc_access_scan",
            "DC_Access_Procedure_scan.pdf",
            "Data Center Physical Access Procedure",
            "acme",
            "sam@acme.test",
            ["tenant:*"],
            "2026-02-03",
            "dc_access",
            1,
            "procedure",
            notes="image-only PDF (OCR)",
        ),
        dc_access_scan,
    ),
    (
        CorpusDoc(
            "remote_work_v1",
            "Remote_Work_Guidelines_v1.docx",
            "Remote Work Guidelines",
            "acme",
            "alice@acme.test",
            ["tenant:*"],
            "2025-03-01",
            "remote_work",
            1,
            "policy",
        ),
        lambda: remote_work_docx(1),
    ),
    (
        CorpusDoc(
            "remote_work_v2",
            "Remote_Work_Guidelines_v2.docx",
            "Remote Work Guidelines",
            "acme",
            "alice@acme.test",
            [],
            "2026-02-01",
            "remote_work",
            2,
            "policy",
            notes="version-level ACL: only role:hr may read v2",
        ),
        lambda: remote_work_docx(2),
    ),
    (
        CorpusDoc(
            "roadmap_2026",
            "Product_Roadmap_2026.pptx",
            "Product Roadmap 2026",
            "acme",
            "sam@acme.test",
            ["tenant:*"],
            "2026-01-10",
            "roadmap",
            1,
            "presentation",
        ),
        roadmap_pptx,
    ),
    (
        CorpusDoc(
            "parking_notice",
            "Parking_Notice.png",
            "Visitor Parking Notice",
            "acme",
            "sam@acme.test",
            ["tenant:*"],
            "2026-03-01",
            "parking",
            1,
            "notice",
            notes="photo/image -> OCR",
        ),
        parking_png,
    ),
    (
        CorpusDoc(
            "globex_merger",
            "Globex_Project_Neptune.pdf",
            "Project Neptune - Acquisition Plan",
            "globex",
            "gary@globex.test",
            ["tenant:*"],
            "2026-05-01",
            "globex_neptune",
            1,
            "plan",
        ),
        globex_merger,
    ),
]

USERS = {
    "acme": [
        ("alice@acme.test", "Alice (admin, security)", ["admin", "security", "editor"], ["it"]),
        ("bob@acme.test", "Bob (engineering)", ["viewer"], ["engineering"]),
        ("fiona@acme.test", "Fiona (finance)", ["finance", "editor"], []),
        ("sam@acme.test", "Sam (security engineer)", ["security", "editor"], ["it"]),
        ("lena@acme.test", "Lena (legal)", ["viewer"], ["legal"]),
        ("hana@acme.test", "Hana (HR)", ["hr", "editor"], []),
        ("audrey@acme.test", "Audrey (auditor)", ["auditor"], []),
    ],
    "globex": [("gary@globex.test", "Gary (Globex admin)", ["admin", "editor"], [])],
}

# version-level grants applied after upload: they replace the document-level grants for
# that version (remote_work v2 is an HR-only version of a tenant-wide document)
VERSION_RESTRICTIONS = {"remote_work_v2": ["role:hr", "role:admin"]}


def generate(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for meta, fn in DOCS:
        (out_dir / meta.file).write_bytes(fn())
        manifest.append(asdict(meta))
    path = out_dir / "manifest.json"
    path.write_text(
        json.dumps(
            {"documents": manifest, "users": USERS, "version_restrictions": VERSION_RESTRICTIONS}, indent=2
        )
    )
    return path
