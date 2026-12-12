"""Tenant isolation, authentication, authorisation, audit trail integrity."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.db import new_session
from app.core.security import utcnow
from app.models import AuditEvent, GxPSystem, UserSession
from app.services.audit import verify_chain
from tests.conftest import PASSWORD, ok


def _system(api, name="LIMS", **kw):
    return ok(api.post("/systems", {"name": name, "gxp_relevant": "yes", **kw}), 201)


def test_rls_blocks_cross_tenant_reads_even_without_filters(tenants, login):
    a, b = tenants
    _system(login(a, "validation_engineer"), "A-system")
    _system(login(b, "validation_engineer"), "B-system")
    db = new_session(tenant_id=a["id"])
    names = {s.name for s in db.scalars(select(GxPSystem))}  # deliberately no tenant filter
    db.close()
    assert "A-system" in names and "B-system" not in names


def test_runtime_role_cannot_bypass_rls(tenants, login):
    a, b = tenants
    _system(login(b, "validation_engineer"), "Secret-B")
    db = new_session(tenant_id=a["id"])
    db.execute(text("SELECT set_config('app.bypass_rls','on',true)"))
    names = {r[0] for r in db.execute(text("SELECT name FROM gxp_systems"))}
    db.close()
    assert "Secret-B" not in names


def test_rls_rejects_insert_into_other_tenant(tenants):
    a, b = tenants
    db = new_session(tenant_id=a["id"])
    db.add(GxPSystem(id=uuid.uuid4(), tenant_id=b["id"], system_code="X-1", name="Injected"))
    with pytest.raises(ProgrammingError):
        db.flush()
    db.rollback()
    db.close()


def test_api_cross_tenant_object_access_returns_404(tenants, login):
    a, b = tenants
    s = _system(login(a, "validation_engineer"))
    r = login(b, "validation_engineer").get(f"/systems/{s['id']}")
    assert r.status_code == 404


def test_permissions_enforced_server_side(tenants, login):
    a, _ = tenants
    auditor = login(a, "auditor")
    assert auditor.post("/systems", {"name": "Nope"}).status_code == 403
    assert auditor.get("/systems").status_code == 200
    assert login(a, "test_executor").get("/admin/users").status_code == 403


def test_site_scoped_admin_cannot_see_other_site(tenants, login):
    a, _ = tenants
    eng = login(a, "validation_engineer")
    s1 = _system(eng, "Site1-sys", site_id=str(a["site_id"]))
    s2 = _system(eng, "Site2-sys", site_id=str(a["site2_id"]))
    sa = login(a, "site_admin")
    names = {s["name"] for s in ok(sa.get("/systems"))}
    assert "Site2-sys" in names and "Site1-sys" not in names
    assert sa.get(f"/systems/{s1['id']}").status_code == 403
    assert sa.get(f"/systems/{s2['id']}").status_code == 200


def test_login_lockout_and_generic_errors(tenants, client):
    a, _ = tenants
    body = {"organisation": a["slug"], "email": f"auditor@{a['slug']}.example.com", "password": "wrong"}
    for _ in range(5):
        r = client.post("/api/auth/login", json=body)
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={**body, "password": PASSWORD})
    assert r.status_code == 423
    r = client.post("/api/auth/login", json={"organisation": "does-not-exist", "email": "x@y.example.com", "password": "x"})
    assert r.status_code == 401 and "Invalid organisation" in r.json()["detail"]


def test_cookie_auth_requires_csrf_header(tenants, client):
    a, _ = tenants
    r = client.post("/api/auth/login", json={"organisation": a["slug"], "email": f"validation_engineer@{a['slug']}.example.com", "password": PASSWORD})
    assert r.status_code == 200
    # TestClient keeps the httpOnly cookie
    assert client.post("/api/systems", json={"name": "No CSRF"}).status_code == 403
    assert client.post("/api/systems", json={"name": "With CSRF", "gxp_relevant": "yes"}, headers={"X-Requested-With": "valcore"}).status_code == 201


def test_idle_session_timeout(tenants, login):
    a, _ = tenants
    api = login(a, "auditor")
    db = new_session(tenant_id=a["id"])
    for s in db.scalars(select(UserSession)):
        s.last_seen_at = utcnow() - timedelta(minutes=90)
    db.commit()
    db.close()
    r = api.get("/systems")
    assert r.status_code == 401 and "inactivity" in r.json()["detail"]


def test_logout_revokes_session(tenants, login):
    a, _ = tenants
    api = login(a, "auditor")
    ok(api.post("/auth/logout"))
    assert api.get("/systems").status_code == 401


def test_password_policy(tenants, login):
    a, _ = tenants
    admin = login(a, "admin")
    r = admin.post("/admin/users", {"email": "weak@x.example.com", "full_name": "Weak", "password": "short", "roles": []})
    assert r.status_code == 422 and "at least" in r.json()["detail"]


def test_mfa_required_after_enrolment(tenants, login, client):
    import pyotp

    a, _ = tenants
    api = login(a, "qa_reviewer")
    secret = ok(api.post("/auth/mfa/setup"))["secret"]
    ok(api.post("/auth/mfa/enable", {"code": pyotp.TOTP(secret).now()}))
    body = {"organisation": a["slug"], "email": f"qa_reviewer@{a['slug']}.example.com", "password": PASSWORD}
    assert client.post("/api/auth/login", json=body).status_code == 401
    assert client.post("/api/auth/login", json={**body, "totp_code": pyotp.TOTP(secret).now()}).status_code == 200


def test_audit_trail_captures_changes_and_is_append_only(tenants, login):
    a, _ = tenants
    api = login(a, "validation_engineer")
    s = _system(api, "Audited")
    ok(api.patch(f"/systems/{s['id']}", {"software_version": "2.0", "change_reason": "Upgrade"}))
    ev = ok(login(a, "auditor").get(f"/audit?entity_type=gxp_systems&entity_id={s['id']}"))["items"]
    upd = [e for e in ev if e["action"] == "update"][0]
    assert upd["changes"]["software_version"] == {"old": None, "new": "2.0"}
    assert upd["reason"] == "Upgrade" and upd["user_name"]
    db = new_session(tenant_id=a["id"])
    with pytest.raises((ProgrammingError, DBAPIError)):
        db.execute(text("UPDATE audit_events SET action='x'"))
        db.flush()
    db.rollback()
    db.close()
    assert ok(login(a, "auditor").get("/audit/verify"))["valid"] is True


def test_audit_chain_detects_tampering(tenants, login, owner_db):
    a, _ = tenants
    _system(login(a, "validation_engineer"), "Tamper target")
    # simulate a privileged attacker (schema owner) disabling the append-only trigger
    owner_db.execute(text("ALTER TABLE audit_events DISABLE TRIGGER USER"))
    owner_db.execute(text("UPDATE audit_events SET reason='forged' WHERE tenant_id = :t AND seq = 2"), {"t": a["id"]})
    res = verify_chain(owner_db, a["id"])
    owner_db.rollback()  # restores the trigger and the original row
    assert res["valid"] is False and res["broken_at_seq"] == 2


def test_role_escalation_prevented(tenants, login):
    a, _ = tenants
    sa = login(a, "site_admin")
    r = sa.post("/admin/users", {"email": "new@x.example.com", "full_name": "New User", "password": PASSWORD, "roles": [{"role_key": "org_admin", "site_id": str(a["site2_id"])}]})
    assert r.status_code == 403
    r = sa.post("/admin/users", {"email": "new2@x.example.com", "full_name": "New User", "password": PASSWORD, "roles": [{"role_key": "auditor", "site_id": str(a["site_id"])}]})
    assert r.status_code == 403  # outside own site scope
    ok(sa.post("/admin/users", {"email": "new3@x.example.com", "full_name": "New User", "password": PASSWORD, "roles": [{"role_key": "auditor", "site_id": str(a["site2_id"])}]}), 201)


def test_audit_event_tenant_scoped(tenants, login):
    a, b = tenants
    _system(login(b, "validation_engineer"), "B only")
    db = new_session(tenant_id=a["id"])
    assert all(e.tenant_id == a["id"] for e in db.scalars(select(AuditEvent)))
    db.close()
