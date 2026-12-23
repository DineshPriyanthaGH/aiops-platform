-- Migration: 002_add_anomaly_incident_and_evidence_constraints.sql
-- Purpose:
--   1. Prevent concurrent creation of duplicate active incidents for the same
--      infrastructure and title.
--   2. Prevent duplicate metric evidence records for the same incident and
--      Prometheus observation timestamp.
-- Notes:
--   - Safe and idempotent (uses IF NOT EXISTS).
--   - Does not modify or delete any existing records.
--   - If pre-existing duplicate rows exist in a production database, deduplicate
--     them before applying these unique indexes.

BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS uq_incidents_active_infra_title
    ON incidents (infrastructure_id, title)
    WHERE status IN ('open', 'investigating');

CREATE UNIQUE INDEX IF NOT EXISTS uq_incident_evidence_dedup_observation
    ON incident_evidence (incident_id, evidence_type, source, title, observed_at)
    WHERE observed_at IS NOT NULL AND source IS NOT NULL;

COMMIT;
