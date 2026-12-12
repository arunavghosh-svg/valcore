"""Enterprise dashboard KPIs (all computed live from records)."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select

from app.api.deps import Ctx, require
from app.api.inventory import project_progress
from app.models import Deviation, Document, GxPSystem, Project, RiskItem, WorkflowInstance, WorkflowTask

router = APIRouter(tags=["dashboard"])

ACTIVE = ("planning", "specification", "risk_assessment", "testing", "reporting")


@router.get("/dashboard")
def dashboard(ctx: Ctx = Depends(require("dashboard.read"))):
    db, tid = ctx.db, ctx.tenant_id
    today = date.today()
    sysq = select(GxPSystem).where(GxPSystem.tenant_id == tid, GxPSystem.is_active.is_(True))
    projq = select(Project).where(Project.tenant_id == tid)
    if ctx.principal.site_ids is not None:
        sysq = sysq.where(or_(GxPSystem.site_id.is_(None), GxPSystem.site_id.in_(ctx.principal.site_ids)))
        projq = projq.where(or_(Project.site_id.is_(None), Project.site_id.in_(ctx.principal.site_ids)))
    systems = list(db.scalars(sysq))
    projects = list(db.scalars(projq))
    active = [p for p in projects if p.lifecycle_status in ACTIVE]
    pending_tasks = db.scalar(select(func.count()).select_from(WorkflowTask).join(WorkflowInstance, WorkflowTask.instance_id == WorkflowInstance.id).where(WorkflowTask.tenant_id == tid, WorkflowTask.status == "pending", WorkflowInstance.status == "active")) or 0
    overdue_wf = db.scalar(select(func.count()).where(WorkflowInstance.tenant_id == tid, WorkflowInstance.status == "active", WorkflowInstance.due_date < today)) or 0
    devs = list(db.scalars(select(Deviation).where(Deviation.tenant_id == tid)))
    open_devs = [d for d in devs if d.status not in ("closed", "cancelled")]
    risks = list(db.scalars(select(RiskItem).where(RiskItem.tenant_id == tid)))
    risk_dist = {lv: sum(1 for r in risks if (r.residual_level or r.initial_level) == lv) for lv in ("low", "medium", "high", "critical")}
    gxp_systems = [s for s in systems if s.gxp_relevant == "yes"]
    overdue_reviews = [s for s in gxp_systems if s.next_periodic_review and s.next_periodic_review < today]
    val_status = {}
    for s in systems:
        val_status[s.validation_status] = val_status.get(s.validation_status, 0) + 1
    equipment = [s for s in systems if s.system_type in ("equipment", "instrument", "facility", "utility")]
    docs_due = list(db.scalars(select(Document).where(Document.tenant_id == tid, Document.review_due.is_not(None), Document.review_due <= today + timedelta(days=90))))
    progress = []
    for p in active:
        pr = project_progress(ctx, p.id)
        progress.append({"id": str(p.id), "code": p.project_code, "name": p.name, "status": p.lifecycle_status, "strategy": p.validation_strategy, "completion_pct": pr["completion_pct"], "target_end_date": p.target_end_date.isoformat() if p.target_end_date else None})
    avg_completion = round(sum(x["completion_pct"] for x in progress) / len(progress), 1) if progress else 0.0
    compliant = sum(1 for s in gxp_systems if s.validation_status == "validated" and not (s.next_periodic_review and s.next_periodic_review < today))
    return {
        "kpis": {
            "total_projects": len(projects), "active_projects": len(active), "pending_approvals": pending_tasks, "overdue_workflows": overdue_wf,
            "open_deviations": len(open_devs), "outstanding_capas": None, "overdue_periodic_reviews": len(overdue_reviews),
            "validation_completion_pct": avg_completion, "gxp_systems": len(gxp_systems), "systems_total": len(systems),
            "systems_compliant": compliant, "compliance_pct": round(100 * compliant / len(gxp_systems), 1) if gxp_systems else 0.0,
            "expiring_documents": len(docs_due),
        },
        "not_yet_available": {"outstanding_capas": "CAPA module is Phase 3"},
        "risk_distribution": risk_dist,
        "validation_status": val_status,
        "qualification_status": [{"id": str(s.id), "code": s.system_code, "name": s.name, "type": s.system_type, "validation_status": s.validation_status, "calibration_due": s.calibration_due.isoformat() if s.calibration_due else None} for s in equipment],
        "project_progress": sorted(progress, key=lambda x: x["code"]),
        "overdue_reviews": [{"id": str(s.id), "code": s.system_code, "name": s.name, "due": s.next_periodic_review.isoformat()} for s in overdue_reviews],
        "open_deviations": [{"id": str(d.id), "code": d.deviation_code, "title": d.title, "severity": d.severity, "project_id": str(d.project_id) if d.project_id else None} for d in open_devs[:10]],
        "expiring_documents": [{"id": str(d.id), "doc_number": d.doc_number, "title": d.title, "review_due": d.review_due.isoformat()} for d in docs_due],
    }
