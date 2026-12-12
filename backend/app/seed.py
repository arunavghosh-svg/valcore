"""Seed a synthetic demonstration organisation.

Usage:  python -m app.seed            (idempotent: skips if demo tenant exists)
        python -m app.seed --reset    (drops demo + platform tenants' data first – dev only)

All data is synthetic. Every record is created through the same services as the API,
so workflows, e-signatures, audit trail and traceability are genuine.
"""
from __future__ import annotations

import sys
import uuid
from datetime import date, timedelta

from sqlalchemy import select, text

import app.services.audit  # noqa: F401
from app.ai.rag import add_knowledge
from app.api.deps import compute_principal
from app.core.db import new_session, owner_session, set_session_tenant
from app.core.security import hash_password, utcnow
from app.models import (
    GxPAssessment,
    GxPSystem,
    KnowledgeDocument,
    Project,
    ProjectTemplate,
    Requirement,
    RiskAssessment,
    RiskItem,
    RiskMethodology,
    Role,
    Site,
    SystemRelationship,
    Tenant,
    TestCase,
    TestExecution,
    TestStepResult,
    User,
    UserRole,
    WorkflowInstance,
    WorkflowTask,
)
from app.seed_regulatory import NOTE, REGULATORY_LIBRARY, TENANT_SOPS
from app.services.common import next_code, next_number, snapshot, to_dict
from app.services.documents import create_document
from app.services.provisioning import provision_tenant
from app.services.risk import evaluate_assessment, score
from app.services.traceability import create_link
from app.services.workflow import act_on_task, start_workflow

DEMO_PASSWORD = "Valcore!Demo2026"
ORG = "meridian"

USERS = [
    ("admin", "Morgan Ellis", "IT & Quality Systems Administrator", ["org_admin"]),
    ("val.manager", "Priya Raman", "Validation Manager", ["validation_manager"]),
    ("val.engineer", "Tomás Byrne", "Senior Validation Engineer", ["validation_engineer"]),
    ("qa.manager", "Helen Okafor", "QA Manager", ["qa_manager"]),
    ("qa.reviewer", "Jonas Weber", "QA Specialist", ["qa_reviewer"]),
    ("author", "Aoife Kelly", "Technical Writer", ["document_author"]),
    ("tester", "Sam Lindqvist", "Test Analyst", ["test_executor"]),
    ("system.owner", "Rafael Duarte", "QC Laboratory Manager (LIMS System Owner)", ["system_owner"]),
    ("auditor", "Grace Nakamura", "Internal Auditor", ["auditor"]),
]


class Seeder:
    def __init__(self, db):
        self.db = db
        self.users: dict[str, User] = {}

    def as_(self, key: str):
        u = self.users[key]
        self.db.info["user_id"], self.db.info["user_name"] = u.id, u.full_name
        self.db.refresh(u)
        return compute_principal(u, uuid.uuid4())

    def approve(self, entity_type, entity_id, submitter: str, signers: list[str]):
        p = self.as_(submitter)
        inst = start_workflow(self.db, p, entity_type, entity_id)
        self._sign_through(inst, signers)
        return inst

    def _sign_through(self, inst, signers, stop_after: int | None = None):
        done = 0
        while True:
            self.db.refresh(inst)
            if inst.status != "active":
                return
            pending = list(self.db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.status == "pending")))
            if not pending or (stop_after is not None and done >= stop_after):
                return
            t = pending[0]
            signed_ids = {x.completed_by for x in self.db.scalars(select(WorkflowTask).where(WorkflowTask.instance_id == inst.id, WorkflowTask.status == "approved"))}
            for key in signers:
                pr = self.as_(key)
                if set(t.allowed_roles) & pr.role_keys and pr.user_id not in signed_ids:
                    act_on_task(self.db, pr, t.id, "approved", DEMO_PASSWORD, None, "Reviewed – acceptable.")
                    done += 1
                    break
            else:
                raise RuntimeError(f"No seed signer for task {t.step_name} roles {t.allowed_roles}")


def seed_platform_kb() -> None:
    db = owner_session()
    try:
        if db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.tenant_id.is_(None)).limit(1)):
            return
        for st, auth, ref, title, content in REGULATORY_LIBRARY:
            add_knowledge(db, tenant_id=None, source_type=st, authority=auth, reference=ref, title=title, source_version="summary-2026.1", content=content, content_note=NOTE)
        db.commit()
    finally:
        db.close()


def reset() -> None:
    db = owner_session()
    try:
        # Dev-only reset as the schema owner. Row-level immutability triggers do not fire on TRUNCATE,
        # and the runtime app role has no TRUNCATE privilege, so this is not available to the API.
        tables = [r[0] for r in db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'"))]
        db.execute(text("TRUNCATE " + ", ".join(tables) + " CASCADE"))
        db.commit()
    finally:
        db.close()


def main(argv: list[str]) -> None:
    if "--reset" in argv:
        reset()
    seed_platform_kb()
    db = new_session()
    if db.scalar(select(Tenant).where(Tenant.slug == ORG)):
        print("Demo tenant already exists – nothing to do (use --reset to recreate).")
        return
    today = date.today()

    # ---------------------------------------------------------- platform tenant + super admin
    plat, padmin = provision_tenant(db, name="VALCORE Platform Operations", slug="platform", admin_email="superadmin@valcore.example", admin_name="Platform Super Admin", admin_password=DEMO_PASSWORD)
    padmin.is_super_admin = True
    db.commit()
    db.close()

    # ---------------------------------------------------------- demo organisation
    db = new_session()
    tenant, admin = provision_tenant(db, name="Meridian Biologics Ltd (synthetic demo)", slug=ORG, admin_email=f"admin@{ORG}.example", admin_name=USERS[0][1], admin_password=DEMO_PASSWORD)
    db.commit()
    db.close()
    db = new_session(tenant_id=tenant.id)
    tid = tenant.id
    admin = db.get(User, admin.id)
    s = Seeder(db)
    roles = {r.key: r for r in db.scalars(select(Role).where(Role.tenant_id == tid))}
    sites = {}
    for code, name, stype in [("DUB-MFG", "Dublin Drug Substance Manufacturing", "manufacturing"), ("CRK-MFG", "Cork Fill-Finish Manufacturing", "manufacturing"), ("GAL-QCL", "Galway QC Laboratory", "laboratory")]:
        site = Site(id=uuid.uuid4(), tenant_id=tid, code=code, name=name, site_type=stype)
        db.add(site)
        sites[code] = site
    db.flush()
    admin.job_title = USERS[0][2]
    s.users["admin"] = admin
    for key, name, title, rkeys in USERS[1:]:
        u = User(id=uuid.uuid4(), tenant_id=tid, email=f"{key}@{ORG}.example", full_name=name, job_title=title, password_hash=hash_password(DEMO_PASSWORD), password_changed_at=utcnow())
        db.add(u)
        db.flush()
        for rk in rkeys:
            db.add(UserRole(tenant_id=tid, user_id=u.id, role_id=roles[rk].id))
        s.users[key] = u
    # site-scoped administrator (ABAC demo)
    sa = User(id=uuid.uuid4(), tenant_id=tid, email=f"site.admin@{ORG}.example", full_name="Ciarán Walsh", job_title="Cork Site Administrator", password_hash=hash_password(DEMO_PASSWORD), password_changed_at=utcnow())
    db.add(sa)
    db.flush()
    db.add(UserRole(tenant_id=tid, user_id=sa.id, role_id=roles["site_admin"].id, site_id=sites["CRK-MFG"].id))
    db.commit()

    s.as_("val.engineer")
    owner = s.users["system.owner"]

    def system(prefix, **kw):
        obj = GxPSystem(id=uuid.uuid4(), tenant_id=tid, system_code=next_code(db, tid, f"system:{prefix}", prefix), **kw)
        db.add(obj)
        db.flush()
        snapshot(db, obj, "gxp_system", "Created", s.users["val.engineer"].id)
        return obj

    lims = system("SYS", name="LabSphere LIMS", site_id=sites["GAL-QCL"].id, system_type="application", gamp_category="4", manufacturer="LabSphere Software (fictional)", supplier="LabSphere Software (fictional)", software_version="8.2", hosting_model="on_premise", intended_use="Management of QC samples, test results, specifications and certificate-of-analysis data for batch release.", business_process="QC testing & batch release", department="Quality Control", gxp_relevant="yes", impact_type="direct", patient_safety_impact="high", product_quality_impact="high", data_integrity_impact="high", criticality="high", has_electronic_records=True, has_electronic_signatures=True, system_owner_id=owner.id, validation_status="in_validation", next_periodic_review=today + timedelta(days=200), infrastructure_dependencies="Windows Server 2022 VM cluster; PostgreSQL; Active Directory")
    cds = system("SYS", name="ChromaVault CDS", site_id=sites["GAL-QCL"].id, system_type="application", gamp_category="4", manufacturer="ChromaVault Inc. (fictional)", supplier="ChromaVault Inc. (fictional)", software_version="3.11", hosting_model="on_premise", intended_use="Acquisition and processing of HPLC/UPLC chromatographic data.", business_process="QC analytical testing", gxp_relevant="yes", impact_type="direct", patient_safety_impact="high", product_quality_impact="high", data_integrity_impact="high", criticality="high", has_electronic_records=True, has_electronic_signatures=True, validation_status="validated", last_validated_on=today - timedelta(days=400), next_periodic_review=today - timedelta(days=20))
    mes = system("SYS", name="ForgeMES Manufacturing Execution", site_id=sites["DUB-MFG"].id, system_type="application", gamp_category="5", supplier="Forge Industrial Software (fictional)", software_version="2024.2", hosting_model="hybrid", intended_use="Electronic batch records and execution of manufacturing instructions.", business_process="Drug substance manufacturing", gxp_relevant="yes", impact_type="direct", patient_safety_impact="high", product_quality_impact="high", data_integrity_impact="high", criticality="high", has_electronic_records=True, has_electronic_signatures=True, validation_status="validated", last_validated_on=today - timedelta(days=250), next_periodic_review=today + timedelta(days=110))
    eqms = system("SYS", name="QualiTrack eQMS", system_type="application", gamp_category="4", supplier="QualiTrack Cloud (fictional)", software_version="SaaS 2026.R3", hosting_model="saas", intended_use="Deviation, CAPA, change control and training records.", business_process="Quality management system", gxp_relevant="yes", impact_type="indirect", patient_safety_impact="medium", product_quality_impact="medium", data_integrity_impact="high", criticality="medium", has_electronic_records=True, has_electronic_signatures=True, validation_status="planned", next_periodic_review=None)
    erp = system("SYS", name="Atlas ERP – Inventory & QA status", system_type="application", gamp_category="4", supplier="Atlas Business Systems (fictional)", software_version="12.4", hosting_model="iaas", intended_use="Material status (quarantine/released), inventory and batch genealogy.", business_process="Materials management", gxp_relevant="yes", impact_type="indirect", patient_safety_impact="medium", product_quality_impact="medium", data_integrity_impact="medium", criticality="medium", has_electronic_records=True, validation_status="validated", last_validated_on=today - timedelta(days=900), next_periodic_review=today - timedelta(days=75))
    ac = system("EQ", name="Steam Autoclave AC-01 (Getinge-type, fictional)", site_id=sites["CRK-MFG"].id, system_type="equipment", gamp_category="3", manufacturer="SteriTech (fictional)", asset_tag="CRK-AC-01", intended_use="Terminal sterilisation of components and equipment parts.", gxp_relevant="yes", impact_type="direct", patient_safety_impact="high", product_quality_impact="high", data_integrity_impact="medium", criticality="high", has_electronic_records=True, validation_status="in_validation", calibration_due=today + timedelta(days=45))
    pw = system("EQ", name="Parts Washer PW-02", site_id=sites["CRK-MFG"].id, system_type="equipment", gamp_category="3", manufacturer="CleanLine (fictional)", asset_tag="CRK-PW-02", intended_use="Automated cleaning of change parts prior to sterilisation.", gxp_relevant="yes", impact_type="direct", patient_safety_impact="medium", product_quality_impact="high", data_integrity_impact="low", criticality="medium", validation_status="validated", last_validated_on=today - timedelta(days=300), calibration_due=today - timedelta(days=5))
    br = system("EQ", name="Single-use Bioreactor BR-2000", site_id=sites["DUB-MFG"].id, system_type="equipment", gamp_category="4", manufacturer="BioScale (fictional)", asset_tag="DUB-BR-2000", intended_use="Upstream cell culture production at 2000 L scale.", gxp_relevant="yes", impact_type="direct", patient_safety_impact="high", product_quality_impact="high", data_integrity_impact="high", criticality="high", has_electronic_records=True, validation_status="validated", last_validated_on=today - timedelta(days=150), calibration_due=today + timedelta(days=120))
    for a, b, rt, flow in [(cds, lims, "interfaces_with", "Reported results → LIMS"), (lims, erp, "interfaces_with", "Batch disposition status → ERP"), (mes, erp, "interfaces_with", "Material consumption / genealogy"), (br, mes, "controls", "Process parameters")]:
        db.add(SystemRelationship(tenant_id=tid, source_id=a.id, target_id=b.id, relationship_type=rt, data_flow=flow))
    db.add(ProjectTemplate(tenant_id=tid, name="CSV – GAMP Category 4 configured product", validation_strategy="csv_traditional", deliverables=["VP", "URS", "RA", "OQ", "PQ", "TM", "VSR"], description="Standard deliverables for configured GxP applications."))
    db.add(ProjectTemplate(tenant_id=tid, name="CSA – Lean assurance for indirect-impact SaaS", validation_strategy="csa_risk_based", deliverables=["VP", "URS", "RA", "TM", "VSR"]))
    db.commit()

    def project(**kw):
        p = Project(id=uuid.uuid4(), tenant_id=tid, project_code=next_code(db, tid, "project", "VP"), **kw)
        db.add(p)
        db.flush()
        snapshot(db, p, "project", "Created", s.users["val.engineer"].id)
        return p

    u = s.users
    csv = project(name="LabSphere LIMS 8.2 Upgrade Validation", description="Validation of the LIMS upgrade from 7.4 to 8.2 including new stability module.", site_id=sites["GAL-QCL"].id, department="Quality Control", business_process="QC testing & batch release", system_id=lims.id, owner_id=owner.id, qa_rep_id=u["qa.manager"].id, validation_lead_id=u["val.manager"].id, start_date=today - timedelta(days=90), target_end_date=today + timedelta(days=45), validation_strategy="csv_traditional", gxp_classification="GxP – direct impact", criticality="high", lifecycle_status="testing")
    csa = project(name="QualiTrack eQMS Implementation (CSA)", description="Risk-based assurance of the SaaS eQMS for deviation and CAPA management.", department="Quality Assurance", business_process="Quality management system", system_id=eqms.id, owner_id=u["qa.manager"].id, qa_rep_id=u["qa.reviewer"].id, validation_lead_id=u["val.engineer"].id, start_date=today - timedelta(days=30), target_end_date=today + timedelta(days=120), validation_strategy="csa_risk_based", gxp_classification="GxP – indirect impact", criticality="medium", lifecycle_status="specification")
    cqv = project(name="Autoclave AC-01 Requalification (CQV)", description="Periodic requalification of steam autoclave AC-01 including thermometric mapping.", site_id=sites["CRK-MFG"].id, department="Engineering", business_process="Sterilisation", system_id=ac.id, owner_id=owner.id, qa_rep_id=u["qa.reviewer"].id, validation_lead_id=u["val.manager"].id, start_date=today - timedelta(days=14), target_end_date=today + timedelta(days=60), validation_strategy="cqv", gxp_classification="GMP – direct impact equipment", criticality="high", lifecycle_status="risk_assessment")
    db.commit()

    # ---------------------------------------------------------- GxP assessment (approved)
    from app.models import AssessmentTemplate

    tpl = db.scalar(select(AssessmentTemplate).where(AssessmentTemplate.tenant_id == tid))
    snap = {"key": tpl.key, "name": tpl.name, "template_version": tpl.template_version, "questions": tpl.questions, "scoring": tpl.scoring}
    answers = {"gxp_records": "yes", "gxp_decision": "yes", "patient_safety": "yes", "product_quality": "yes", "data_integrity": "yes", "regulatory_submission": "yes", "e_records": "yes", "e_signatures": "yes", "process_criticality": "high", "customisation": "configured"}
    ga = GxPAssessment(id=uuid.uuid4(), tenant_id=tid, assessment_code=next_code(db, tid, "gxpa", "GXPA"), title="GxP impact assessment – LabSphere LIMS 8.2", system_id=lims.id, project_id=csv.id, template_id=tpl.id, template_snapshot=snap, answers=answers, result=evaluate_assessment(snap, answers), rationale="LIMS holds GxP release data and applies e-signatures to results; direct impact on product quality and patient safety. Full lifecycle validation with scripted testing of high-risk functions.", author_id=u["val.engineer"].id)
    db.add(ga)
    db.commit()
    s.approve("gxp_assessment", ga.id, "val.engineer", ["system.owner", "qa.manager"])
    ga2 = GxPAssessment(id=uuid.uuid4(), tenant_id=tid, assessment_code=next_code(db, tid, "gxpa", "GXPA"), title="GxP impact assessment – QualiTrack eQMS", system_id=eqms.id, project_id=csa.id, template_id=tpl.id, template_snapshot=snap, answers={**answers, "patient_safety": "no", "gxp_decision": "no", "customisation": "standard", "process_criticality": "medium"}, rationale="eQMS stores GxP quality records but does not directly control product.", author_id=u["val.engineer"].id)
    ga2.result = evaluate_assessment(snap, ga2.answers)
    db.add(ga2)
    db.commit()

    # ---------------------------------------------------------- URS (approved)
    def req(p, spec, title, desc, cat, crit, ac_, gxp=True, risk=None, by="val.engineer"):
        r = Requirement(id=uuid.uuid4(), tenant_id=tid, project_id=p.id, req_code=f"{spec}-{next_number(db, tid, f'req:{p.id}:{spec}'):03d}", spec_type=spec, title=title, description=desc, category=cat, criticality=crit, gxp_impact=gxp, risk_level=risk, acceptance_criteria=ac_, owner_id=owner.id, created_by=u[by].id)
        db.add(r)
        db.flush()
        snapshot(db, r, "requirement", "Created", u[by].id)
        return r

    s.as_("val.engineer")
    R = [
        req(csv, "URS", "Unique user accounts", "The system shall require a unique user ID and password for every user; shared accounts shall not be possible.", "security", "high", "Attempt to create duplicate user IDs is rejected; login requires unique credentials.", risk="high"),
        req(csv, "URS", "Role-based access", "The system shall restrict functions (result entry, review, approval, configuration) according to configurable roles.", "security", "high", "Users without the reviewer role cannot review results.", risk="high"),
        req(csv, "URS", "Audit trail of results", "The system shall record a secure, time-stamped audit trail of creation, modification and deletion of GxP data, including old value, new value, user and reason for change.", "data_integrity", "high", "Changing a result creates an audit entry with old/new values, user, timestamp and mandatory reason.", risk="high"),
        req(csv, "URS", "Electronic signatures on results", "The system shall apply electronic signatures showing printed name, date/time and meaning, linked to the signed record.", "regulatory", "high", "Signed result displays name, timestamp and meaning; signature cannot be copied to another record.", risk="high"),
        req(csv, "URS", "Specification limit checks", "The system shall automatically evaluate results against the approved specification and flag out-of-specification results.", "functional", "high", "Result outside limit is flagged OOS and blocks automatic approval.", risk="high"),
        req(csv, "URS", "Sample login", "The system shall allow registration of samples with unique sample IDs linked to batch and material.", "functional", "medium", "Sample IDs are unique and linked to batch number.", risk="medium"),
        req(csv, "URS", "Certificate of analysis", "The system shall generate a certificate of analysis from approved results only.", "functional", "medium", "CoA cannot be generated while any result is unapproved.", risk="medium"),
        req(csv, "URS", "Stability study scheduling", "The system shall schedule stability pull points according to the approved protocol.", "functional", "medium", "Pull points generated match protocol time points.", risk="medium"),
        req(csv, "URS", "Data backup", "System data shall be backed up daily and restorable within 24 hours.", "technical", "medium", "Restore test completes successfully within 24 hours.", risk="medium"),
        req(csv, "URS", "Report formatting", "Standard reports shall display the company logo and page numbering.", "business", "low", "Reports show logo and 'page x of y'.", gxp=False, risk="low"),
    ]
    db.commit()
    for r in R:
        s.approve("requirement", r.id, "val.engineer", ["system.owner", "val.manager", "qa.reviewer", "qa.manager"])
    db.commit()

    # ---------------------------------------------------------- Risk assessment (FMEA, approved)
    fmea = db.scalar(select(RiskMethodology).where(RiskMethodology.tenant_id == tid, RiskMethodology.method_type == "product"))
    msnap = to_dict(fmea, exclude=("tenant_id", "created_at", "updated_at"))

    def risk_assessment(p, sys_, title, rtype="system_risk"):
        ra = RiskAssessment(id=uuid.uuid4(), tenant_id=tid, assessment_code=next_code(db, tid, "ra", "RA"), title=title, assessment_type=rtype, project_id=p.id if p else None, system_id=sys_.id, methodology_id=fmea.id, methodology_snapshot=msnap, scope=title, author_id=u["val.engineer"].id)
        db.add(ra)
        db.flush()
        return ra

    def risk_item(ra, hazard, effect, cause, init, controls, resid, reqs=(), step=None):
        n = next_number(db, tid, f"risk:{ra.id}")
        i = RiskItem(id=uuid.uuid4(), tenant_id=tid, assessment_id=ra.id, project_id=ra.project_id, risk_code=f"R-{n:03d}", process_step=step, hazard=hazard, effect=effect, cause=cause, initial_scores=init, controls=controls, control_type="technical", residual_scores=resid, owner_id=owner.id)
        i.initial_score, i.initial_level = score(msnap, init)
        if resid:
            i.residual_score, i.residual_level = score(msnap, resid)
        i.acceptance_status = "open" if (i.residual_level or i.initial_level) == "low" else "mitigation_required"
        db.add(i)
        db.flush()
        for r in reqs:
            create_link(db, tid, u["val.engineer"].id, "requirement", r.id, "risk_item", i.id)
        return i

    ra = risk_assessment(csv, lims, "LIMS 8.2 functional risk assessment (FMEA)")
    items = [
        risk_item(ra, "Result modified without trace", "Undetected falsification of release data", "Audit trail misconfigured after upgrade", {"S": 5, "O": 3, "D": 4}, "Audit trail enabled for all GxP tables; OQ verification; periodic audit-trail review", {"S": 5, "O": 1, "D": 2}, [R[2]], "Result entry"),
        risk_item(ra, "OOS result not flagged", "Non-conforming batch released", "Specification limits not migrated", {"S": 5, "O": 2, "D": 4}, "Automated limit check; migration verification; scripted OQ", {"S": 5, "O": 1, "D": 2}, [R[4]], "Result evaluation"),
        risk_item(ra, "Unauthorised approval", "Results approved by untrained user", "Role mapping errors during upgrade", {"S": 4, "O": 3, "D": 3}, "Role matrix verification; access review", {"S": 4, "O": 1, "D": 2}, [R[1], R[0]], "Approval"),
        risk_item(ra, "Signature not linked to record", "Signature transferable – Part 11 non-compliance", "Defect in new signature module", {"S": 4, "O": 2, "D": 3}, "Supplier assessment of signature module; OQ test", {"S": 4, "O": 1, "D": 2}, [R[3]], "Approval"),
        risk_item(ra, "Stability pull point missed", "Stability data gap", "Incorrect schedule calculation", {"S": 3, "O": 3, "D": 3}, "Scripted test of schedule generation", {"S": 3, "O": 2, "D": 3}, [R[7]], "Stability"),
        risk_item(ra, "Backup restore failure", "Loss of GxP records", "Backup job not covering new schema", {"S": 5, "O": 2, "D": 3}, "Restore test during IQ; monitoring alerts", {"S": 5, "O": 1, "D": 2}, [R[8]], "Infrastructure"),
    ]
    db.commit()
    so = s.as_("system.owner")
    for i in items:
        if i.residual_level != "low":
            i.acceptance_status, i.acceptance_rationale, i.accepted_by, i.accepted_at = "accepted", "Residual risk acceptable given scripted verification and periodic review controls.", so.user_id, utcnow()
    db.commit()
    s.approve("risk_assessment", ra.id, "val.engineer", ["val.manager", "system.owner", "qa.manager"])
    db.commit()

    # ---------------------------------------------------------- Test cases (approved) + executions
    def tc(p, ttype, title, objective, steps, reqs, risk="high"):
        prefix = ttype if ttype in ("IQ", "OQ", "PQ", "UAT") else "TC"
        t = TestCase(id=uuid.uuid4(), tenant_id=tid, project_id=p.id, test_code=f"{prefix}-{next_number(db, tid, f'test:{p.id}:{prefix}'):03d}", title=title, test_type=ttype, approach="scripted", objective=objective, preconditions="Test environment LIMS-VAL built per IQ; test users provisioned.", steps=[{"n": n + 1, "instruction": a, "expected": b} for n, (a, b) in enumerate(steps)], acceptance_criteria="All steps pass.", risk_level=risk, created_by=u["val.engineer"].id)
        db.add(t)
        db.flush()
        snapshot(db, t, "test_case", "Created", u["val.engineer"].id)
        for r in reqs:
            create_link(db, tid, u["val.engineer"].id, "requirement", r.id, "test_case", t.id)
        return t

    s.as_("val.engineer")
    T = [
        tc(csv, "OQ", "Audit trail captures result changes", "Verify audit trail of result modification.", [("Log in as analyst and enter result 98.5% for sample S-001.", "Result saved."), ("Modify result to 99.1% and enter reason 'transcription error'.", "System requires reason; change saved."), ("Open audit trail for S-001.", "Entry shows old 98.5, new 99.1, user, timestamp, reason.")], [R[2]]),
        tc(csv, "OQ", "Role-based access to approval", "Verify only reviewers can approve results.", [("Log in as analyst; attempt to approve result.", "Approve function unavailable."), ("Log in as reviewer; approve result.", "Approval succeeds.")], [R[1], R[0]]),
        tc(csv, "OQ", "Electronic signature manifestation", "Verify signature shows name, date/time and meaning.", [("Approve a result with e-signature (re-enter password).", "Password re-entry required."), ("View approved result and printout.", "Printed name, date/time (UTC) and meaning 'Approved' displayed.")], [R[3]]),
        tc(csv, "OQ", "OOS detection against specification", "Verify automatic OOS flag.", [("Enter result 89.0% where spec is 95.0–105.0%.", "Result flagged OOS (red)."), ("Attempt to generate CoA.", "CoA generation blocked.")], [R[4], R[6]]),
        tc(csv, "OQ", "Stability pull schedule generation", "Verify stability schedule.", [("Create stability study with protocol T0, T3, T6, T12 months.", "Study created."), ("Review generated pull points.", "Pull dates at 0, 3, 6 and 12 months from start.")], [R[7]], risk="medium"),
    ]
    db.commit()
    for t in T:
        s.approve("test_case", t.id, "val.engineer", ["val.manager", "qa.reviewer"])
    db.commit()

    from app.models import Deviation

    def execute(t, outcomes, deviation=None):
        p = s.as_("tester")
        run = 1 + (db.scalar(select(TestExecution.run_number).where(TestExecution.test_case_id == t.id).order_by(TestExecution.run_number.desc()).limit(1)) or 0)
        ex = TestExecution(id=uuid.uuid4(), tenant_id=tid, test_case_id=t.id, project_id=t.project_id, test_case_version=t.version, run_number=run, environment="LIMS-VAL", status="in_progress", executed_by=p.user_id, started_at=utcnow())
        db.add(ex)
        db.flush()
        create_link(db, tid, p.user_id, "test_case", t.id, "test_execution", ex.id)
        failed = False
        for st, (outcome, actual) in zip(t.steps, outcomes):
            sr = TestStepResult(tenant_id=tid, execution_id=ex.id, step_number=st["n"], instruction=st["instruction"], expected_result=st["expected"], actual_result=actual, outcome=outcome, executed_by=p.user_id, executed_at=utcnow())
            if outcome == "fail":
                failed = True
                d = Deviation(id=uuid.uuid4(), tenant_id=tid, deviation_code=next_code(db, tid, "deviation", "DEV"), project_id=t.project_id, title=deviation[0], description=deviation[1], severity="major", identified_at=utcnow(), identified_by=p.user_id, impact_assessment="CoA generation for OOS batches could release non-conforming product. No production impact: validation environment only.")
                db.add(d)
                db.flush()
                sr.deviation_id = d.id
                create_link(db, tid, p.user_id, "test_execution", ex.id, "deviation", d.id)
            db.add(sr)
        ex.status, ex.result, ex.completed_at = "executed", ("fail" if failed else "pass"), utcnow()
        db.flush()
        return ex

    ok = lambda n: [("pass", "As expected.")] * n  # noqa: E731
    e1 = execute(T[0], [("pass", "Result saved."), ("pass", "Reason dialog shown; saved."), ("pass", "Audit entry shows 98.5 → 99.1, user tester, 2026 timestamp, reason.")])
    e2 = execute(T[1], ok(2))
    e3 = execute(T[2], ok(2))
    e4 = execute(T[3], [("pass", "Flagged OOS."), ("fail", "CoA was generated although result OOS.")], deviation=("CoA generated for OOS result", "During OQ-004 step 2 the CoA was generated despite an OOS result. Suspected configuration of CoA release rule."))
    e5 = execute(T[4], ok(2))
    db.commit()
    for e in (e1, e2, e3, e4):
        s.approve("test_execution", e.id, "tester", ["val.manager", "qa.reviewer"])
    db.commit()
    # e5 left executed (awaiting review submission)

    # ---------------------------------------------------------- Documents
    s.as_("val.engineer")
    vp, vpv = create_document(db, tid, u["val.engineer"].id, doc_type_key="VP", title="Validation Plan – LabSphere LIMS 8.2 Upgrade", project_id=csv.id)
    urs_doc, ursv = create_document(db, tid, u["val.engineer"].id, doc_type_key="URS", title="User Requirements Specification – LabSphere LIMS 8.2", project_id=csv.id)
    ra_doc, _ = create_document(db, tid, u["val.engineer"].id, doc_type_key="RA", title="System Risk Assessment – LIMS 8.2", project_id=csv.id)
    s.as_("author")
    oq_doc, oqv = create_document(db, tid, u["author"].id, doc_type_key="OQ", title="Operational Qualification Protocol – LIMS 8.2", project_id=csv.id)
    s.as_("val.engineer")
    create_document(db, tid, u["val.engineer"].id, doc_type_key="TM", title="Traceability Matrix – LIMS 8.2", project_id=csv.id)
    vsr, _ = create_document(db, tid, u["val.engineer"].id, doc_type_key="VSR", title="Validation Summary Report – LIMS 8.2 (DRAFT)", project_id=csv.id)
    db.commit()
    s.approve("document_version", vpv.id, "val.engineer", ["val.manager", "qa.manager"])
    s.approve("document_version", ursv.id, "val.engineer", ["val.manager", "qa.manager"])
    p_author = s.as_("author")
    start_workflow(db, p_author, "document_version", oqv.id)  # left pending for demo inbox
    db.commit()

    # ---------------------------------------------------------- CSA project content (drafts)
    s.as_("val.engineer")
    for title, desc, crit in [("Deviation record workflow", "The system shall route deviation records through configurable investigation and approval steps.", "high"), ("CAPA due-date tracking", "The system shall track CAPA due dates and notify owners before they become overdue.", "medium"), ("Training record linkage", "The system shall link SOP revisions to required training assignments.", "medium"), ("Supplier-hosted backup", "The supplier shall back up tenant data daily with documented restore testing.", "high")]:
        req(csa, "URS", title, desc, "functional" if "backup" not in title.lower() else "technical", crit, "Verified by unscripted testing / supplier evidence")
    risk_assessment(csa, eqms, "eQMS CSA risk assessment (intended use & process risk)")
    create_document(db, tid, u["val.engineer"].id, doc_type_key="VP", title="CSA Assurance Plan – QualiTrack eQMS", project_id=csa.id)

    # ---------------------------------------------------------- CQV project content
    acr = [
        req(cqv, "URS", "Sterilisation hold temperature", "The autoclave shall maintain 121.1 °C (−0/+3 °C) at all load probes for the programmed hold time.", "performance", "high", "All probes ≥121.1 °C and ≤124.1 °C during hold.", risk="high"),
        req(cqv, "URS", "Air removal (Bowie-Dick)", "The autoclave shall pass a daily air-removal test.", "performance", "high", "Uniform colour change on Bowie-Dick indicator.", risk="high"),
        req(cqv, "URS", "Cycle data record", "The controller shall record cycle data (time, temperature, pressure) as an electronic record with audit trail.", "data_integrity", "high", "Cycle report retrievable and audit trail enabled.", risk="high"),
    ]
    iq1 = tc(cqv, "IQ", "Verify installation of temperature probes and calibration", "Confirm probes installed per drawing and calibrated.", [("Check probe tags against P&ID.", "All probes match."), ("Verify calibration certificates are current.", "Certificates valid.")], [acr[0]])
    tc(cqv, "PQ", "Thermometric mapping – maximum load", "Demonstrate temperature uniformity with maximum load configuration.", [("Place 12 thermocouples per mapping diagram; run 3 consecutive cycles.", "All probes within 121.1–124.1 °C during hold; F0 ≥ 15 min.")], [acr[0]])
    db.add(Deviation(id=uuid.uuid4(), tenant_id=tid, deviation_code=next_code(db, tid, "deviation", "DEV"), project_id=cqv.id, title="Mapping probe TC-07 failed pre-calibration", description="Thermocouple TC-07 read 0.8 °C outside tolerance at pre-mapping calibration check.", severity="minor", identified_at=utcnow(), identified_by=u["val.engineer"].id))

    # ---------------------------------------------------------- DIRA sample (as risk assessment of type 'dira'; dedicated DIRA module = Phase 3)
    dira = risk_assessment(None, cds, "DIRA – ChromaVault CDS (ALCOA+)", rtype="dira")
    for hz, eff, init, ctrl, res in [
        ("Shared analyst login on instrument PC (Attributable)", "Data cannot be attributed to an individual", {"S": 5, "O": 3, "D": 4}, "Named accounts enforced; Windows auto-logon disabled", {"S": 5, "O": 1, "D": 2}),
        ("Audit trail review not performed (Original/Accurate)", "Manipulation of integration undetected", {"S": 5, "O": 3, "D": 4}, "Risk-based audit trail review SOP; review checklist", {}),
        ("Local data folders writable (Enduring)", "Raw data deleted or overwritten", {"S": 5, "O": 2, "D": 4}, "Server-side storage; OS permissions locked", {"S": 5, "O": 1, "D": 3}),
        ("Instrument clock not synchronised (Contemporaneous)", "Incorrect timestamps", {"S": 3, "O": 3, "D": 3}, "NTP sync to domain controller", {"S": 3, "O": 1, "D": 2}),
    ]:
        risk_item(dira, hz, eff, "See ALCOA+ principle", init, ctrl, res)
    db.commit()

    # ---------------------------------------------------------- tenant knowledge base (SOPs)
    for st, auth, ref, title, content in TENANT_SOPS:
        add_knowledge(db, tenant_id=tid, source_type=st, authority=auth, reference=ref, title=title, source_version="3.0", content=content, content_note="Synthetic demo SOP")
    db.commit()

    # ---------------------------------------------------------- second tenant (for isolation demo)
    db2 = new_session()
    t2, _ = provision_tenant(db2, name="Harbour Devices GmbH (synthetic)", slug="harbour", admin_email="admin@harbour.example", admin_name="Lena Fischer", admin_password=DEMO_PASSWORD)
    set_session_tenant(db2, t2.id)
    db2.add(GxPSystem(id=uuid.uuid4(), tenant_id=t2.id, system_code="SYS-0001", name="Harbour Complaint Handling System", system_type="application", gxp_relevant="yes"))
    db2.commit()

    insts = db.scalar(select(text("count(*)")).select_from(WorkflowInstance))
    print(f"Seeded tenant '{ORG}' ({tenant.id}) with {insts} workflow instances. Demo password for all users: {DEMO_PASSWORD}")
    print("Users: " + ", ".join(f"{k}@{ORG}.example" for k, *_ in USERS) + f", site.admin@{ORG}.example")
    print("Platform super admin: superadmin@valcore.example (organisation 'platform')")


if __name__ == "__main__":
    main(sys.argv[1:])
