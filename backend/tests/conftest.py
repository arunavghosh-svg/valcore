"""Integration test fixtures. Tests run against a real PostgreSQL database so that
row-level security, triggers and grants are exercised exactly as in production."""
from __future__ import annotations

import os
import uuid

os.environ.setdefault("VALCORE_DATABASE_URL", "postgresql+psycopg://valcore_app:valcore_app@localhost:5432/valcore_test")
os.environ.setdefault("VALCORE_MIGRATION_DATABASE_URL", "postgresql+psycopg://valcore_owner:valcore_owner@localhost:5432/valcore_test")
os.environ["VALCORE_ENV"] = "test"
os.environ["VALCORE_AI_PROVIDER"] = "none"
os.environ["VALCORE_BCRYPT_ROUNDS"] = "4"
os.environ.setdefault("VALCORE_STORAGE_PATH", "/tmp/valcore-test-storage")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.db import new_session, owner_session  # noqa: E402
from app.models import Role, Site, User, UserRole  # noqa: E402
from app.services.provisioning import provision_tenant  # noqa: E402

PASSWORD = "Test!Password2026"
HERE = os.path.dirname(os.path.dirname(__file__))


@pytest.fixture(scope="session", autouse=True)
def database():
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "alembic"))
    cfg.attributes["url"] = get_settings().migration_database_url
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    from app.seed import seed_platform_kb

    seed_platform_kb()
    yield


@pytest.fixture()
def client():
    from app.main import app

    return TestClient(app)


def _make_tenant(slug: str) -> dict:
    db = new_session()
    tenant, admin = provision_tenant(db, name=f"Tenant {slug}", slug=slug, admin_email=f"admin@{slug}.example.com", admin_name="Admin", admin_password=PASSWORD)
    tid = tenant.id
    site = Site(id=uuid.uuid4(), tenant_id=tid, code="S1", name="Site One")
    site2 = Site(id=uuid.uuid4(), tenant_id=tid, code="S2", name="Site Two")
    db.add_all([site, site2])
    roles = {r.key: r for r in db.scalars(select(Role).where(Role.tenant_id == tid))}
    users = {"admin": admin.id}
    from app.core.security import hash_password

    for key in ["validation_manager", "validation_engineer", "qa_manager", "qa_reviewer", "test_executor", "system_owner", "auditor", "document_author"]:
        u = User(id=uuid.uuid4(), tenant_id=tid, email=f"{key}@{slug}.example.com", full_name=key.replace("_", " ").title(), password_hash=hash_password(PASSWORD))
        db.add(u)
        db.flush()
        db.add(UserRole(tenant_id=tid, user_id=u.id, role_id=roles[key].id))
        users[key] = u.id
    sa = User(id=uuid.uuid4(), tenant_id=tid, email=f"site_admin@{slug}.example.com", full_name="Site Admin", password_hash=hash_password(PASSWORD))
    db.add(sa)
    db.flush()
    db.add(UserRole(tenant_id=tid, user_id=sa.id, role_id=roles["site_admin"].id, site_id=site2.id))
    users["site_admin"] = sa.id
    db.commit()
    db.close()
    return {"id": tid, "slug": slug, "users": users, "site_id": site.id, "site2_id": site2.id}


@pytest.fixture()
def tenants():
    a = _make_tenant(f"ta-{uuid.uuid4().hex[:8]}")
    b = _make_tenant(f"tb-{uuid.uuid4().hex[:8]}")
    return a, b


class Api:
    def __init__(self, client: TestClient, token: str):
        self.c = client
        self.h = {"Authorization": f"Bearer {token}"}

    def get(self, url, **kw):
        return self.c.get(f"/api{url}", headers=self.h, **kw)

    def post(self, url, json=None, **kw):
        return self.c.post(f"/api{url}", headers=self.h, json=json, **kw)

    def patch(self, url, json=None):
        return self.c.patch(f"/api{url}", headers=self.h, json=json)

    def put(self, url, json=None):
        return self.c.put(f"/api{url}", headers=self.h, json=json)

    def delete(self, url, **kw):
        return self.c.delete(f"/api{url}", headers=self.h, **kw)


@pytest.fixture()
def login(client):
    def _login(tenant: dict, key: str) -> Api:
        email = f"{key}@{tenant['slug']}.example.com" if key != "admin" else f"admin@{tenant['slug']}.example.com"
        r = client.post("/api/auth/login", json={"organisation": tenant["slug"], "email": email, "password": PASSWORD})
        assert r.status_code == 200, r.text
        return Api(client, r.json()["access_token"])

    return _login


@pytest.fixture()
def owner_db():
    s = owner_session()
    yield s
    s.rollback()
    s.close()


def ok(r, code=200):
    assert r.status_code == code, f"{r.status_code}: {r.text}"
    return r.json()


def sign_pending(api_by_role: dict[str, Api], instance: dict, password=PASSWORD) -> dict:
    """Sign every pending task with the first provided user holding a matching role."""
    inst = instance
    for _ in range(10):
        pending = [t for t in inst["tasks"] if t["status"] == "pending"]
        if inst["status"] != "active" or not pending:
            return inst
        t = pending[0]
        for role, api in api_by_role.items():
            if role in t["allowed_roles"]:
                inst = ok(api.post(f"/workflows/tasks/{t['id']}/sign", {"decision": "approved", "password": password}))
                break
        else:
            raise AssertionError(f"no signer for {t['allowed_roles']}")
    return inst


@pytest.fixture()
def app_db():
    def _db(tenant_id):
        return new_session(tenant_id=tenant_id)

    return _db


__all__ = ["ok", "sign_pending", "PASSWORD", "text"]
