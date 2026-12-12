"""Row-level security, immutability triggers and least-privilege grants.

Revision ID: 0002
Revises: 0001
"""
from alembic import op

from app.models import SHARED_READ_TABLES, TENANT_TABLES

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APP_ROLE = "valcore_app"
TENANT_EXPR = "nullif(current_setting('app.tenant_id', true), '')::uuid"
# The bypass flag is honoured only for non-runtime roles (migrations / platform seeding as owner);
# the application role can never bypass tenant isolation, even if it sets the flag.
BYPASS_EXPR = f"(current_setting('app.bypass_rls', true) = 'on' AND current_user <> '{APP_ROLE}')"
# Append-only tables: the runtime role may only INSERT and SELECT.
APPEND_ONLY = ["audit_events", "electronic_signatures", "record_versions"]


def upgrade() -> None:
    op.execute(f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN CREATE ROLE {APP_ROLE} LOGIN; END IF; END $$;")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")

    for t in TENANT_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {t} "
            f"USING (tenant_id = {TENANT_EXPR} OR {BYPASS_EXPR}) "
            f"WITH CHECK (tenant_id = {TENANT_EXPR} OR {BYPASS_EXPR})"
        )
        if t in APPEND_ONLY:
            op.execute(f"GRANT SELECT, INSERT ON {t} TO {APP_ROLE}")
        else:
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {APP_ROLE}")

    for t in SHARED_READ_TABLES:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY shared_read ON {t} FOR SELECT USING (tenant_id IS NULL OR tenant_id = {TENANT_EXPR} OR {BYPASS_EXPR})")
        op.execute(f"CREATE POLICY tenant_write ON {t} FOR ALL USING (tenant_id = {TENANT_EXPR} OR {BYPASS_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR} OR {BYPASS_EXPR})")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {APP_ROLE}")

    # Tenants are not RLS-protected (needed to resolve the login organisation); no DELETE.
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON tenants TO {APP_ROLE}")

    # ---- immutability triggers
    op.execute("""
        CREATE OR REPLACE FUNCTION valcore_forbid_change() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'Records in % are immutable (attempted %)', TG_TABLE_NAME, TG_OP
            USING ERRCODE = 'insufficient_privilege';
        END; $$ LANGUAGE plpgsql;
    """)
    for t in APPEND_ONLY:
        op.execute(f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION valcore_forbid_change()")

    # Locked (approved) document versions: content, hash and version numbers can never change.
    op.execute("""
        CREATE OR REPLACE FUNCTION valcore_protect_locked_version() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            IF OLD.locked THEN RAISE EXCEPTION 'Approved document versions cannot be deleted' USING ERRCODE = 'insufficient_privilege'; END IF;
            RETURN OLD;
          END IF;
          IF OLD.locked AND (NEW.content IS DISTINCT FROM OLD.content OR NEW.content_hash IS DISTINCT FROM OLD.content_hash
                             OR NEW.major IS DISTINCT FROM OLD.major OR NEW.minor IS DISTINCT FROM OLD.minor
                             OR NEW.locked IS DISTINCT FROM OLD.locked OR NEW.document_id IS DISTINCT FROM OLD.document_id) THEN
            RAISE EXCEPTION 'Approved document version % .% is locked and cannot be modified', OLD.major, OLD.minor
              USING ERRCODE = 'insufficient_privilege';
          END IF;
          RETURN NEW;
        END; $$ LANGUAGE plpgsql;
    """)
    op.execute("CREATE TRIGGER document_versions_locked BEFORE UPDATE OR DELETE ON document_versions FOR EACH ROW EXECUTE FUNCTION valcore_protect_locked_version()")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS document_versions_locked ON document_versions")
    for t in APPEND_ONLY:
        op.execute(f"DROP TRIGGER IF EXISTS {t}_immutable ON {t}")
    op.execute("DROP FUNCTION IF EXISTS valcore_protect_locked_version()")
    op.execute("DROP FUNCTION IF EXISTS valcore_forbid_change()")
    for t in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {t}")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
    for t in SHARED_READ_TABLES:
        op.execute(f"DROP POLICY IF EXISTS shared_read ON {t}")
        op.execute(f"DROP POLICY IF EXISTS tenant_write ON {t}")
        op.execute(f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY")
