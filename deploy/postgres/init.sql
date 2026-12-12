-- Executed once by the official postgres image on first start.
-- Two roles: the schema owner (migrations only) and the runtime application role.
-- The application role does NOT own tables, so FORCE ROW LEVEL SECURITY applies to it.
-- Passwords here are for local/demo use only; production uses managed secrets.
CREATE ROLE valcore_owner LOGIN PASSWORD 'valcore_owner';
CREATE ROLE valcore_app LOGIN PASSWORD 'valcore_app';
CREATE DATABASE valcore OWNER valcore_owner;
\connect valcore
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO valcore_owner;
GRANT USAGE ON SCHEMA public TO valcore_app;
