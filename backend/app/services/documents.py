"""Controlled document management: numbering, template rendering, revisions, export."""
from __future__ import annotations

import hashlib
import io
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import (
    Deviation,
    Document,
    DocumentTemplate,
    DocumentType,
    DocumentVersion,
    GxPAssessment,
    GxPSystem,
    Project,
    Requirement,
    RiskAssessment,
    RiskItem,
    TestCase,
    TestExecution,
)
from app.services.common import bad_request, conflict, next_number
from app.services.traceability import build_matrix
from app.services.workflow import signatures_for


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def allocate_number(db: Session, tenant_id, dtype: DocumentType) -> str:
    n = next_number(db, tenant_id, f"doc:{dtype.key}")
    try:
        return dtype.numbering_pattern.format(prefix=dtype.prefix, key=dtype.key, seq=n)
    except (KeyError, ValueError, IndexError) as exc:
        raise bad_request(f"Invalid numbering pattern for document type {dtype.key}") from exc


# ---------------------------------------------------------------- rendering
def _md_table(headers: list[str], rows: list[list]) -> str:
    def esc(v):
        return str(v if v is not None else "").replace("|", "/").replace("\n", " ")

    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def _section(db: Session, tenant_id, project: Project | None, system: GxPSystem | None, name: str, arg: str | None) -> str:
    if name == "system_profile":
        if not system:
            return "_No system linked._"
        rows = [["System ID", system.system_code], ["Name", system.name], ["Type", system.system_type], ["GAMP category", system.gamp_category], ["Supplier", system.supplier], ["Version", system.software_version], ["Hosting", system.hosting_model], ["GxP relevant", system.gxp_relevant], ["Impact", system.impact_type], ["Electronic records", "Yes" if system.has_electronic_records else "No"], ["Electronic signatures", "Yes" if system.has_electronic_signatures else "No"], ["Intended use", system.intended_use]]
        return _md_table(["Attribute", "Value"], rows)
    if not project:
        return "_No project linked._"
    if name == "requirements":
        q = select(Requirement).where(Requirement.project_id == project.id, Requirement.status != "obsolete")
        if arg:
            q = q.where(Requirement.spec_type == arg)
        reqs = list(db.scalars(q.order_by(Requirement.req_code)))
        if not reqs:
            return "_No requirements recorded._"
        return _md_table(["ID", "Requirement", "Category", "Criticality", "GxP", "Acceptance criteria", "Status"], [[r.req_code, f"{r.title}: {r.description}", r.category, r.criticality, "Y" if r.gxp_impact else "N", r.acceptance_criteria, r.status] for r in reqs])
    if name == "risk_register":
        ras = list(db.scalars(select(RiskAssessment).where(RiskAssessment.project_id == project.id)))
        items = list(db.scalars(select(RiskItem).where(RiskItem.assessment_id.in_([r.id for r in ras] or [uuid.uuid4()])).order_by(RiskItem.risk_code)))
        if not items:
            return "_No risks recorded._"
        return _md_table(["Risk", "Failure mode / hazard", "Effect", "Initial", "Controls", "Residual", "Acceptance"], [[i.risk_code, i.hazard, i.effect, f"{i.initial_level} ({i.initial_score})", i.controls, f"{i.residual_level or '-'} ({i.residual_score or '-'})", i.acceptance_status] for i in items])
    if name == "test_cases":
        q = select(TestCase).where(TestCase.project_id == project.id, TestCase.status != "obsolete")
        if arg:
            q = q.where(TestCase.test_type == arg)
        tcs = list(db.scalars(q.order_by(TestCase.test_code)))
        if not tcs:
            return "_No test cases defined._"
        parts = []
        for t in tcs:
            parts.append(f"### {t.test_code} – {t.title}\n\n**Objective:** {t.objective}\n\n**Preconditions:** {t.preconditions or 'None'}\n\n" + _md_table(["Step", "Instruction", "Expected result", "Actual result", "Pass/Fail", "Initials/Date"], [[s.get("n"), s.get("instruction"), s.get("expected"), "", "", ""] for s in t.steps]))
        return "\n\n".join(parts)
    if name == "test_summary":
        tcs = list(db.scalars(select(TestCase).where(TestCase.project_id == project.id).order_by(TestCase.test_code)))
        rows = []
        for t in tcs:
            ex = db.scalars(select(TestExecution).where(TestExecution.test_case_id == t.id).order_by(TestExecution.run_number.desc())).first()
            rows.append([t.test_code, t.title, t.test_type, ex.run_number if ex else "-", ex.result if ex else "not executed", ex.status if ex else "-"])
        return _md_table(["Test", "Title", "Type", "Run", "Result", "Review status"], rows) if rows else "_No tests._"
    if name == "trace_matrix":
        m = build_matrix(db, tenant_id, project.id)
        rows = [[r["requirement"]["code"], r["requirement"]["title"], ", ".join(x["code"] for x in r["risks"]) or "-", ", ".join(f"{t['code']} ({t['latest_result'] or 'n/e'})" for t in r["tests"]) or "-", ", ".join(d["code"] for d in r["deviations"]) or "-", "Yes" if r["verified"] else "No"] for r in m["rows"]]
        s = m["summary"]
        return f"Requirements: {s['requirements']} · Test coverage: {s['test_coverage_pct']}% · Verified: {s['verification_pct']}% · Open gaps: {s['gap_count']}\n\n" + _md_table(["Requirement", "Title", "Risks", "Tests (latest result)", "Deviations", "Verified"], rows)
    if name == "deviations":
        devs = list(db.scalars(select(Deviation).where(Deviation.project_id == project.id).order_by(Deviation.deviation_code)))
        return _md_table(["ID", "Title", "Severity", "Status", "Impact"], [[d.deviation_code, d.title, d.severity, d.status, d.impact_assessment] for d in devs]) if devs else "_No deviations recorded._"
    if name == "gxp_assessment":
        a = db.scalars(select(GxPAssessment).where(GxPAssessment.project_id == project.id).order_by(GxPAssessment.created_at.desc())).first()
        if not a:
            return "_No GxP assessment recorded._"
        r = a.result or {}
        return _md_table(["Item", "Outcome"], [["Assessment", a.assessment_code], ["Status", a.status], ["GxP relevant", "Yes" if r.get("gxp_relevant") else "No"], ["Impact", r.get("impact_type")], ["Criticality", r.get("criticality")], ["Recommended approach", r.get("recommended_approach")], ["Rationale", a.rationale]])
    return f"_Unknown section '{name}'._"


_PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z_.:0-9]+)\s*\}\}")


def render_template(db: Session, tenant_id, body: str, doc: Document) -> str:
    project = db.get(Project, doc.project_id) if doc.project_id else None
    system = db.get(GxPSystem, doc.system_id) if doc.system_id else (db.get(GxPSystem, project.system_id) if project and project.system_id else None)
    values = {
        "doc.number": doc.doc_number, "doc.title": doc.title, "date": utcnow().date().isoformat(),
        "project.code": project.project_code if project else "", "project.name": project.name if project else "",
        "project.strategy": project.validation_strategy if project else "", "project.description": (project.description or "") if project else "",
        "system.code": system.system_code if system else "", "system.name": system.name if system else "",
        "system.intended_use": (system.intended_use or "") if system else "", "system.gamp_category": system.gamp_category if system else "",
    }

    def repl(m: re.Match) -> str:
        key = m.group(1)
        if key.startswith("section:"):
            parts = key.split(":")
            return _section(db, tenant_id, project, system, parts[1], parts[2] if len(parts) > 2 else None)
        return str(values.get(key, m.group(0)))

    return _PLACEHOLDER.sub(repl, body)


def create_document(db: Session, tenant_id, user_id, *, doc_type_key: str, title: str, project_id=None, system_id=None, content: str | None = None, template_id=None, ai_generation_id=None) -> tuple[Document, DocumentVersion]:
    dtype = db.scalar(select(DocumentType).where(DocumentType.tenant_id == tenant_id, DocumentType.key == doc_type_key, DocumentType.is_active.is_(True)))
    if dtype is None:
        raise bad_request(f"Unknown or inactive document type '{doc_type_key}'")
    doc = Document(id=uuid.uuid4(), tenant_id=tenant_id, doc_number=allocate_number(db, tenant_id, dtype), title=title, doc_type_key=doc_type_key, project_id=project_id, system_id=system_id, owner_id=user_id, status="draft")
    db.add(doc)
    db.flush()
    tpl = None
    if content is None:
        q = select(DocumentTemplate).where(DocumentTemplate.tenant_id == tenant_id, DocumentTemplate.doc_type_key == doc_type_key, DocumentTemplate.status == "active")
        if template_id:
            q = q.where(DocumentTemplate.id == template_id)
        tpl = db.scalars(q.order_by(DocumentTemplate.template_version.desc())).first()
        if tpl is None:
            raise bad_request(f"No active template for '{doc_type_key}'; provide content or configure a template")
        content = render_template(db, tenant_id, tpl.body, doc)
    v = DocumentVersion(id=uuid.uuid4(), tenant_id=tenant_id, document_id=doc.id, major=1, minor=0, content=content, content_hash=content_hash(content), status="draft", template_id=tpl.id if tpl else None, ai_generation_id=ai_generation_id, created_by=user_id, created_at=utcnow(), change_summary="Initial draft")
    db.add(v)
    doc.current_version_id = v.id
    db.flush()
    return doc, v


def update_draft(db: Session, v: DocumentVersion, content: str) -> None:
    if v.locked or v.status not in ("draft",):
        raise conflict("Only draft versions can be edited; create a new revision of approved documents")
    v.content = content
    v.content_hash = content_hash(content)


def new_revision(db: Session, doc: Document, user_id, change_summary: str, regenerate: bool = False) -> DocumentVersion:
    if not change_summary or len(change_summary.strip()) < 5:
        raise bad_request("A change summary is required for a new revision")
    latest = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id).order_by(DocumentVersion.major.desc(), DocumentVersion.minor.desc())).first()
    if latest.status in ("draft", "in_review"):
        raise conflict(f"Version {latest.label} is still {latest.status}; finish or cancel it first")
    content = latest.content
    template_id = latest.template_id
    if regenerate and template_id:
        tpl = db.get(DocumentTemplate, template_id)
        content = render_template(db, doc.tenant_id, tpl.body, doc)
    v = DocumentVersion(id=uuid.uuid4(), tenant_id=doc.tenant_id, document_id=doc.id, major=latest.major + 1, minor=0, content=content, content_hash=content_hash(content), status="draft", template_id=template_id, created_by=user_id, created_at=utcnow(), change_summary=change_summary)
    db.add(v)
    doc.current_version_id = v.id
    doc.version += 1
    db.flush()
    return v


# ---------------------------------------------------------------- export
def _blocks(md: str):
    """Very small Markdown subset parser: headings, tables, bullets, paragraphs."""
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip():
            i += 1
            continue
        if ln.startswith("#"):
            level = len(ln) - len(ln.lstrip("#"))
            yield ("h", min(level, 4), ln.lstrip("#").strip())
            i += 1
        elif ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c) or not any(cells):
                    rows.append(cells)
                i += 1
            yield ("table", rows)
        elif re.match(r"^\s*[-*]\s+", ln):
            yield ("bullet", re.sub(r"^\s*[-*]\s+", "", ln))
            i += 1
        else:
            para = [ln]
            i += 1
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "|")) and not re.match(r"^\s*[-*]\s+", lines[i]):
                para.append(lines[i].rstrip())
                i += 1
            yield ("p", " ".join(para))


def _strip_md(s: str) -> str:
    return re.sub(r"(\*\*|__|_|`)", "", s)


def _manifest_rows(db: Session, v: DocumentVersion) -> list[list[str]]:
    return [[s.signer_name, s.meaning.replace("_", " ").title(), s.decision, s.signed_at.strftime("%Y-%m-%d %H:%M:%S UTC"), s.meaning_text, s.signature_hash[:16]] for s in signatures_for(db, "document_version", v.id)]


def export_docx(db: Session, doc: Document, v: DocumentVersion) -> bytes:
    from docx import Document as Docx
    from docx.shared import Pt, RGBColor

    d = Docx()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(10)
    sec = d.sections[0]
    sec.header.paragraphs[0].text = f"{doc.doc_number}  |  {doc.title}  |  Version {v.label}  |  Status: {v.status.upper()}"
    sec.footer.paragraphs[0].text = f"Content SHA-256: {v.content_hash}  |  Generated {utcnow():%Y-%m-%d %H:%M UTC} by VALCORE"
    if v.status != "approved":
        p = d.add_paragraph()
        r = p.add_run("UNCONTROLLED DRAFT – NOT APPROVED FOR USE")
        r.bold = True
        r.font.color.rgb = RGBColor(0xB0, 0x00, 0x20)
    if v.ai_generation_id:
        d.add_paragraph(f"Contains AI-assisted content (generation {v.ai_generation_id}); reviewed and approved by humans only via the signatures below.")
    for b in _blocks(v.content):
        if b[0] == "h":
            d.add_heading(_strip_md(b[2]), level=b[1])
        elif b[0] == "p":
            d.add_paragraph(_strip_md(b[1]))
        elif b[0] == "bullet":
            d.add_paragraph(_strip_md(b[1]), style="List Bullet")
        elif b[0] == "table" and b[1]:
            rows = b[1]
            ncol = max(len(r) for r in rows)
            t = d.add_table(rows=len(rows), cols=ncol)
            t.style = "Table Grid"
            for ri, row in enumerate(rows):
                for ci in range(ncol):
                    t.cell(ri, ci).text = _strip_md(row[ci]) if ci < len(row) else ""
                    if ri == 0:
                        for run in t.cell(ri, ci).paragraphs[0].runs:
                            run.bold = True
    d.add_heading("Electronic Signature Manifestation", level=1)
    rows = _manifest_rows(db, v)
    if rows:
        t = d.add_table(rows=len(rows) + 1, cols=6)
        t.style = "Table Grid"
        for ci, h in enumerate(["Signed by", "Meaning", "Decision", "Date/time", "Statement", "Signature ID"]):
            t.cell(0, ci).text = h
        for ri, r in enumerate(rows, start=1):
            for ci, c in enumerate(r):
                t.cell(ri, ci).text = c
    else:
        d.add_paragraph("No electronic signatures have been applied to this version.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def export_pdf(db: Session, doc: Document, v: DocumentVersion) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("small", fontSize=8, leading=10)
    buf = io.BytesIO()

    def on_page(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawString(15 * mm, 287 * mm, f"{doc.doc_number} | {doc.title[:70]} | v{v.label} | {v.status.upper()}")
        canvas.drawString(15 * mm, 8 * mm, f"SHA-256 {v.content_hash[:32]}…  Page {canvas.getPageNumber()}")
        if v.status != "approved":
            canvas.setFont("Helvetica-Bold", 40)
            canvas.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.12))
            canvas.translate(105 * mm, 150 * mm)
            canvas.rotate(45)
            canvas.drawCentredString(0, 0, "UNCONTROLLED DRAFT")
        canvas.restoreState()

    story = []

    def tbl(rows):
        ncol = max(len(r) for r in rows)
        data = [[Paragraph(escape(_strip_md(r[c] if c < len(r) else "")), small) for c in range(ncol)] for r in rows]
        t = Table(data, repeatRows=1, colWidths=[180 * mm / ncol] * ncol)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.92, 0.94, 0.97)), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    if v.ai_generation_id:
        story.append(Paragraph(f"<i>Contains AI-assisted content (generation {v.ai_generation_id}); human review and approval recorded below.</i>", small))
    for b in _blocks(v.content):
        if b[0] == "h":
            story.append(Paragraph(escape(_strip_md(b[2])), styles[f"Heading{min(b[1], 3)}"]))
        elif b[0] == "p":
            story.append(Paragraph(escape(_strip_md(b[1])), styles["BodyText"]))
        elif b[0] == "bullet":
            story.append(Paragraph("• " + escape(_strip_md(b[1])), styles["BodyText"]))
        elif b[0] == "table" and b[1]:
            story.append(tbl(b[1]))
            story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Electronic Signature Manifestation", styles["Heading2"]))
    rows = _manifest_rows(db, v)
    story.append(tbl([["Signed by", "Meaning", "Decision", "Date/time", "Statement", "Signature ID"], *rows]) if rows else Paragraph("No electronic signatures have been applied to this version.", styles["BodyText"]))
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=18 * mm, bottomMargin=15 * mm, title=f"{doc.doc_number} {doc.title}").build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
