#!/bin/sh
# Container entrypoint: apply migrations with the owner role, optionally seed the
# synthetic demo organisation, then serve the API with the non-owner app role.
set -e
echo "[valcore] applying database migrations"
alembic upgrade head
if [ "${VALCORE_SEED_DEMO:-false}" = "true" ]; then
  echo "[valcore] seeding synthetic demo data (idempotent)"
  python -m app.seed
fi
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="${VALCORE_FORWARDED_ALLOW_IPS:-127.0.0.1}"
