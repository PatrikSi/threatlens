#!/usr/bin/env bash

# Container-side shell fragments intentionally defer variable expansion.
# shellcheck disable=SC2016

set -Eeuo pipefail
IFS=$'\n\t'
umask 077

readonly EXIT_USAGE=2
readonly EXIT_PREREQUISITE=3
readonly EXIT_APPLY=5
readonly EXIT_VERIFY=6

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
MANIFEST_HELPER="${THREATLENS_RECOVERY_MANIFEST_HELPER:-${SCRIPT_DIR}/recovery_manifest.py}"
ENV_FILE="${THREATLENS_RECOVERY_ENV_FILE:-}"
PROJECT_NAME="${THREATLENS_RECOVERY_PROJECT_NAME:-}"
MANIFEST_PATH="${THREATLENS_RECOVERY_MANIFEST:-}"
VERIFIED_ARCHIVE_SHA256="${THREATLENS_RECOVERY_ARCHIVE_SHA256:-}"
DATABASE_CONTAINER="${THREATLENS_RECOVERY_DATABASE_CONTAINER:-}"
DATABASE_USER="${THREATLENS_RECOVERY_DATABASE_USER:-}"
DATABASE_NAME="${THREATLENS_RECOVERY_DATABASE_NAME:-}"
declare -a COMPOSE_FILES=()
declare -a COMPOSE_COMMAND=()


fail() {
  local exit_code="$1"
  local error_code="$2"
  shift 2
  printf 'ERROR [%s] %s\n' "${error_code}" "$*" >&2
  exit "${exit_code}"
}


require_command() {
  command -v "$1" >/dev/null 2>&1 \
    || fail "${EXIT_PREREQUISITE}" "Q301" "Required command is unavailable: $1"
}


initialize() {
  local phase="$1"
  [[ "${phase}" =~ ^(preflight|apply|verify)$ ]] \
    || fail "${EXIT_USAGE}" "Q201" "Phase must be preflight, apply, or verify"
  if [[ -n "${THREATLENS_RECOVERY_PHASE:-}" && "${THREATLENS_RECOVERY_PHASE}" != "${phase}" ]]; then
    fail "${EXIT_USAGE}" "Q202" "Positional and environment phases do not match"
  fi
  ((BASH_VERSINFO[0] >= 4)) \
    || fail "${EXIT_PREREQUISITE}" "Q315" "Bash 4 or newer is required"
  require_command docker
  require_command python3
  python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' \
    || fail "${EXIT_PREREQUISITE}" "Q316" "Python 3.10 or newer is required"
  [[ -r "${ENV_FILE}" && -f "${ENV_FILE}" && ! -L "${ENV_FILE}" ]] \
    || fail "${EXIT_PREREQUISITE}" "Q302" "Recovery environment file is unavailable or unsafe"
  [[ -n "${MANIFEST_PATH}" ]] \
    || fail "${EXIT_PREREQUISITE}" "Q303" "Recovery manifest was not provided"
  [[ -r "${MANIFEST_HELPER}" && -f "${MANIFEST_HELPER}" && ! -L "${MANIFEST_HELPER}" ]] \
    || fail "${EXIT_PREREQUISITE}" "Q317" "Recovery manifest helper is unavailable or unsafe"

  mapfile -t COMPOSE_FILES <<<"${THREATLENS_RECOVERY_COMPOSE_FILES:-}"
  ((${#COMPOSE_FILES[@]} > 0)) \
    || fail "${EXIT_PREREQUISITE}" "Q304" "No Compose files were provided"
  COMPOSE_COMMAND=(docker compose --env-file "${ENV_FILE}")
  local compose_file
  for compose_file in "${COMPOSE_FILES[@]}"; do
    [[ -r "${compose_file}" && -f "${compose_file}" && ! -L "${compose_file}" ]] \
      || fail "${EXIT_PREREQUISITE}" "Q305" "A recovery Compose file is unavailable or unsafe"
    COMPOSE_COMMAND+=(-f "${compose_file}")
  done
  if [[ -n "${PROJECT_NAME}" ]]; then
    [[ "${PROJECT_NAME}" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] \
      || fail "${EXIT_PREREQUISITE}" "Q306" "Compose project name is invalid"
    COMPOSE_COMMAND+=(--project-name "${PROJECT_NAME}")
  fi
  docker compose version >/dev/null 2>&1 \
    || fail "${EXIT_PREREQUISITE}" "Q307" "Docker Compose v2 is required"
  docker info >/dev/null 2>&1 \
    || fail "${EXIT_PREREQUISITE}" "Q308" "Docker daemon is unavailable"
  local services running
  services="$(compose config --services)" \
    || fail "${EXIT_PREREQUISITE}" "Q309" "Compose configuration could not be rendered"
  grep -Fxq db <<<"${services}" \
    || fail "${EXIT_PREREQUISITE}" "Q310" "Compose service db is unavailable"
  if [[ -n "${DATABASE_CONTAINER}" ]]; then
    [[ "${DATABASE_CONTAINER}" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$ ]] \
      || fail "${EXIT_PREREQUISITE}" "Q318" "Recovery database container identifier is invalid"
    [[ -n "${DATABASE_USER}" && -n "${DATABASE_NAME}" ]] \
      || fail "${EXIT_PREREQUISITE}" "Q319" "Recovery database user and name are required"
    [[ "$(docker inspect --format '{{.State.Running}}' "${DATABASE_CONTAINER}" 2>/dev/null || true)" == "true" ]] \
      || fail "${EXIT_PREREQUISITE}" "Q320" "Recovery database container is not running"
  else
    running="$(compose ps --services --status running)" \
      || fail "${EXIT_PREREQUISITE}" "Q311" "Running Compose services could not be inspected"
    grep -Fxq db <<<"${running}" \
      || fail "${EXIT_PREREQUISITE}" "Q312" "Compose service db is not running"
  fi
}


compose() {
  "${COMPOSE_COMMAND[@]}" "$@"
}


manifest_field() {
  python3 "${MANIFEST_HELPER}" field --backup "${MANIFEST_PATH}" --name "$1"
}


archive_checksum() {
  if [[ -z "${VERIFIED_ARCHIVE_SHA256}" ]]; then
    manifest_field archive_sha256
    return
  fi
  [[ "${VERIFIED_ARCHIVE_SHA256}" =~ ^[0-9a-f]{64}$ ]] || return 1
  local declared_checksum
  declared_checksum="$(python3 "${MANIFEST_HELPER}" declared-field \
    --backup "${MANIFEST_PATH}" --name archive_sha256 2>/dev/null)" || return 1
  [[ "${VERIFIED_ARCHIVE_SHA256}" == "${declared_checksum}" ]] || return 1
  printf '%s\n' "${VERIFIED_ARCHIVE_SHA256}"
}


run_psql() {
  if [[ -n "${DATABASE_CONTAINER}" ]]; then
    docker exec --interactive \
      --env "THREATLENS_RECOVERY_DATABASE_USER=${DATABASE_USER}" \
      --env "THREATLENS_RECOVERY_DATABASE_NAME=${DATABASE_NAME}" \
      "${DATABASE_CONTAINER}" sh -ceu '
      exec psql --no-psqlrc --set=ON_ERROR_STOP=1 --quiet \
        --username "$THREATLENS_RECOVERY_DATABASE_USER" \
        --dbname "$THREATLENS_RECOVERY_DATABASE_NAME"
    '
    return
  fi
  compose exec -T \
    --env "THREATLENS_RECOVERY_DATABASE_USER=${DATABASE_USER}" \
    --env "THREATLENS_RECOVERY_DATABASE_NAME=${DATABASE_NAME}" \
    db sh -ceu '
    database_user="${THREATLENS_RECOVERY_DATABASE_USER:-$POSTGRES_USER}"
    database_name="${THREATLENS_RECOVERY_DATABASE_NAME:-$POSTGRES_DB}"
    exec psql --no-psqlrc --set=ON_ERROR_STOP=1 --quiet \
      --username "$database_user" --dbname "$database_name"
  '
}


run_psql_with_restore_context() {
  local archive_checksum="$1"
  local audit_id="${2:-}"
  if [[ -n "${DATABASE_CONTAINER}" ]]; then
    docker exec --interactive \
      --env "THREATLENS_RECOVERY_DATABASE_USER=${DATABASE_USER}" \
      --env "THREATLENS_RECOVERY_DATABASE_NAME=${DATABASE_NAME}" \
      --env "THREATLENS_RESTORE_CHECKSUM=${archive_checksum}" \
      --env "THREATLENS_RESTORE_AUDIT_ID=${audit_id}" \
      "${DATABASE_CONTAINER}" sh -ceu '
        exec psql --no-psqlrc --set=ON_ERROR_STOP=1 --quiet \
          --username "$THREATLENS_RECOVERY_DATABASE_USER" \
          --dbname "$THREATLENS_RECOVERY_DATABASE_NAME" \
          --set=restore_checksum="$THREATLENS_RESTORE_CHECKSUM" \
          --set=audit_id="$THREATLENS_RESTORE_AUDIT_ID"
      '
    return
  fi
  compose exec -T \
    --env "THREATLENS_RECOVERY_DATABASE_USER=${DATABASE_USER}" \
    --env "THREATLENS_RECOVERY_DATABASE_NAME=${DATABASE_NAME}" \
    --env "THREATLENS_RESTORE_CHECKSUM=${archive_checksum}" \
    --env "THREATLENS_RESTORE_AUDIT_ID=${audit_id}" \
    db sh -ceu '
      database_user="${THREATLENS_RECOVERY_DATABASE_USER:-$POSTGRES_USER}"
      database_name="${THREATLENS_RECOVERY_DATABASE_NAME:-$POSTGRES_DB}"
      exec psql --no-psqlrc --set=ON_ERROR_STOP=1 --quiet \
        --username "$database_user" --dbname "$database_name" \
        --set=restore_checksum="$THREATLENS_RESTORE_CHECKSUM" \
        --set=audit_id="$THREATLENS_RESTORE_AUDIT_ID"
    '
}


preflight() {
  archive_checksum >/dev/null \
    || fail "${EXIT_PREREQUISITE}" "Q313" "Recovery manifest validation failed"
  if ! run_psql >/dev/null <<'SQL'
DO $preflight$
DECLARE
  missing_columns text;
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_catalog.pg_roles
    WHERE rolname = current_user AND rolsuper
  ) THEN
    RAISE EXCEPTION 'recovery database role requires superuser capability for connection fencing';
  END IF;
  IF NOT EXISTS (
    SELECT 1
    FROM pg_catalog.pg_database AS database
    JOIN pg_catalog.pg_roles AS role ON role.rolname = current_user
    WHERE database.datname = current_database()
      AND (role.rolsuper OR database.datdba = role.oid)
  ) THEN
    RAISE EXCEPTION 'recovery database role must own the application database';
  END IF;
  IF to_regclass('public.users') IS NULL THEN
    RAISE EXCEPTION 'required recovery relation users is missing';
  END IF;
  IF to_regclass('public.api_tokens') IS NULL THEN
    RAISE EXCEPTION 'required recovery relation api_tokens is missing';
  END IF;
  IF to_regclass('public.audit_logs') IS NULL THEN
    RAISE EXCEPTION 'required recovery relation audit_logs is missing';
  END IF;

  SELECT string_agg(required.column_name, ', ' ORDER BY required.column_name)
  INTO missing_columns
  FROM (VALUES
    ('users', 'auth_token_version'),
    ('api_tokens', 'revoked_at'),
    ('audit_logs', 'id'),
    ('audit_logs', 'action'),
    ('audit_logs', 'resource_type'),
    ('audit_logs', 'resource_id'),
    ('audit_logs', 'success'),
    ('audit_logs', 'metadata_json')
  ) AS required(table_name, column_name)
  WHERE NOT EXISTS (
    SELECT 1
    FROM information_schema.columns AS existing
    WHERE existing.table_schema = 'public'
      AND existing.table_name = required.table_name
      AND existing.column_name = required.column_name
  );
  IF missing_columns IS NOT NULL THEN
    RAISE EXCEPTION 'required recovery columns are missing: %', missing_columns;
  END IF;

  SELECT string_agg(
    required.table_name || '.' || required.column_name,
    ', ' ORDER BY required.table_name, required.column_name
  )
  INTO missing_columns
  FROM (VALUES
    ('auth_sessions', 'revoked_at'),
    ('user_passkeys', 'credential_id'),
    ('mfa_login_challenges', 'consumed_at'),
    ('integration_instances', 'enabled'),
    ('integration_instances', 'last_error_at'),
    ('integration_instances', 'last_error'),
    ('integration_subscriptions', 'enabled'),
    ('notification_webhooks', 'enabled'),
    ('automation_executions', 'policy_state'),
    ('automation_executions', 'policy_revision'),
    ('automation_executions', 'status'),
    ('automation_executions', 'updated_at'),
    ('automation_policy_updates', 'execution_id'),
    ('automation_policy_updates', 'revision'),
    ('automation_policy_updates', 'reason'),
    ('automation_policy_updates', 'acknowledged_at'),
    ('automation_policy_updates', 'id'),
    ('automation_receiver_credentials', 'revoked_at'),
    ('publication_consumers', 'id'),
    ('publication_consumers', 'revoked_at'),
    ('publication_consumers', 'retired_at'),
    ('publication_consumers', 'generation'),
    ('publication_consumers', 'sequence'),
    ('publication_subscriptions', 'consumer_id'),
    ('publication_subscriptions', 'publication_id'),
    ('publication_subscriptions', 'last_revision'),
    ('publication_subscriptions', 'withdrawn_at'),
    ('publication_changes', 'id'),
    ('publication_changes', 'consumer_id'),
    ('publication_changes', 'sequence'),
    ('publication_changes', 'publication_id'),
    ('publication_changes', 'revision'),
    ('publication_changes', 'kind'),
    ('publication_changes', 'acknowledged_at'),
    ('indicator_publications', 'id'),
    ('indicator_publications', 'status'),
    ('indicator_publications', 'snapshot_json'),
    ('indicator_publications', 'revision'),
    ('indicator_publications', 'withdrawn_count'),
    ('indicator_publications', 'updated_at'),
    ('integration_events', 'routing_state'),
    ('integration_events', 'claimed_at'),
    ('integration_events', 'last_error'),
    ('integration_deliveries', 'state'),
    ('integration_deliveries', 'claimed_at'),
    ('integration_deliveries', 'not_before'),
    ('integration_deliveries', 'completed_at'),
    ('integration_deliveries', 'dead_lettered_at'),
    ('integration_deliveries', 'last_error_code'),
    ('integration_deliveries', 'last_error_message'),
    ('integration_deliveries', 'last_error_retryable'),
    ('integration_attempts', 'status'),
    ('integration_attempts', 'finished_at'),
    ('integration_attempts', 'error_code'),
    ('integration_attempts', 'error_message'),
    ('integration_attempts', 'retryable'),
    ('notification_webhook_deliveries', 'delivery_state'),
    ('notification_webhook_deliveries', 'success'),
    ('notification_webhook_deliveries', 'claimed_at'),
    ('notification_webhook_deliveries', 'error'),
    ('feeds', 'enabled'),
    ('feeds', 'next_fetch_at'),
    ('feeds', 'dispatch_claimed_at'),
    ('feeds', 'dispatch_backoff_until'),
    ('feeds', 'fetch_fence'),
    ('feeds', 'last_error'),
    ('ai_settings', 'summary_enabled'),
    ('ai_settings', 'relevance_enabled'),
    ('ai_settings', 'daily_brief_enabled'),
    ('ai_settings', 'reporting_enabled'),
    ('ai_settings', 'auto_enrich_new_items'),
    ('ai_task_runs', 'status'),
    ('ai_task_runs', 'reason'),
    ('ai_task_runs', 'error'),
    ('ai_task_runs', 'finished_at'),
    ('ai_task_runs', 'dispatch_next_attempt_at'),
    ('ai_task_runs', 'dispatch_claim_token'),
    ('ai_task_runs', 'dispatch_claim_expires_at'),
    ('research_steps', 'status'),
    ('research_steps', 'error_code'),
    ('research_runs', 'status'),
    ('research_runs', 'cancel_requested'),
    ('research_runs', 'error_code'),
    ('research_runs', 'revision'),
    ('research_runs', 'updated_at'),
    ('research_connectors', 'enabled'),
    ('research_connectors', 'credential_encrypted'),
    ('research_connectors', 'revision'),
    ('research_connector_tools', 'approved'),
    ('research_connector_tools', 'approval_revision'),
    ('ai_workflow_dispatches', 'state'),
    ('ai_daily_briefs', 'status'),
    ('ai_daily_briefs', 'error'),
    ('item_ai_enrichments', 'status'),
    ('item_ai_enrichments', 'error'),
    ('report_schedules', 'enabled'),
    ('report_schedules', 'delivery_enabled'),
    ('report_schedules', 'next_run_at'),
    ('reports', 'delivery_requested'),
    ('reports', 'status'),
    ('reports', 'generation_stage'),
    ('reports', 'generation_lease_token'),
    ('reports', 'generation_lease_expires_at'),
    ('reports', 'error_code'),
    ('reports', 'error'),
    ('report_sections', 'status'),
    ('report_sections', 'error'),
    ('alert_evaluation_requests', 'state'),
    ('alert_evaluation_requests', 'dispatch_claimed_at'),
    ('alert_evaluation_requests', 'claimed_at'),
    ('alert_evaluation_requests', 'lease_token'),
    ('alert_evaluation_requests', 'lease_expires_at'),
    ('alert_evaluation_requests', 'completed_at'),
    ('alert_evaluation_requests', 'last_error_code'),
    ('alert_evaluation_requests', 'last_error_message'),
    ('service_accounts', 'is_active'),
    ('service_accounts', 'disabled_at'),
    ('service_account_credentials', 'revoked_at'),
    ('temporary_elevations', 'status'),
    ('temporary_elevations', 'revision'),
    ('temporary_elevations', 'closed_by_user_id'),
    ('temporary_elevations', 'closed_by_principal_type'),
    ('temporary_elevations', 'closed_by_email_snapshot'),
    ('temporary_elevations', 'closed_at'),
    ('temporary_elevations', 'close_reason'),
    ('temporary_elevations', 'updated_at')
  ) AS required(table_name, column_name)
  WHERE to_regclass('public.' || required.table_name) IS NOT NULL
    AND NOT EXISTS (
      SELECT 1
      FROM information_schema.columns AS existing
      WHERE existing.table_schema = 'public'
        AND existing.table_name = required.table_name
        AND existing.column_name = required.column_name
    );
  IF missing_columns IS NOT NULL THEN
    RAISE EXCEPTION 'optional recovery relations have unsupported columns: %', missing_columns;
  END IF;

  IF to_regclass('public.auth_sessions') IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'auth_sessions' AND column_name = 'revoked_at'
  ) THEN
    RAISE EXCEPTION 'auth_sessions exists without a supported revoked_at column';
  END IF;
  IF to_regclass('public.mfa_login_challenges') IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'mfa_login_challenges'
      AND column_name = 'consumed_at'
  ) THEN
    RAISE EXCEPTION 'mfa_login_challenges exists without a supported consumed_at column';
  END IF;
  IF to_regclass('public.automation_executions') IS NOT NULL
     AND to_regclass('public.automation_policy_updates') IS NULL THEN
    RAISE EXCEPTION 'automation executions require the policy update ledger';
  END IF;
  IF to_regclass('public.publication_consumers') IS NOT NULL AND (
      to_regclass('public.publication_subscriptions') IS NULL
      OR to_regclass('public.publication_changes') IS NULL
      OR to_regclass('public.indicator_publications') IS NULL
  ) THEN
    RAISE EXCEPTION 'publication consumers require their complete withdrawal ledger';
  END IF;
  IF to_regclass('public.integration_instances') IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'integration_instances' AND column_name = 'enabled'
  ) THEN
    RAISE EXCEPTION 'integration_instances exists without a supported enabled column';
  END IF;
  IF to_regclass('public.integration_instances') IS NOT NULL AND EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'integration_instances' AND column_name = 'circuit_state'
  ) AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'integration_instances' AND column_name = 'circuit_open_until'
  ) THEN
    RAISE EXCEPTION 'integration_instances circuit columns are incomplete';
  END IF;
  IF to_regclass('public.integration_subscriptions') IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'integration_subscriptions' AND column_name = 'enabled'
  ) THEN
    RAISE EXCEPTION 'integration_subscriptions exists without a supported enabled column';
  END IF;
  IF to_regclass('public.notification_webhooks') IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'notification_webhooks' AND column_name = 'enabled'
  ) THEN
    RAISE EXCEPTION 'notification_webhooks exists without a supported enabled column';
  END IF;
  IF to_regclass('public.report_schedules') IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'report_schedules' AND column_name = 'delivery_enabled'
  ) THEN
    RAISE EXCEPTION 'report_schedules exists without a supported delivery_enabled column';
  END IF;
  IF to_regclass('public.report_schedules') IS NOT NULL AND EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'report_schedules' AND column_name = 'failure_state'
  ) THEN
    SELECT string_agg(required.column_name, ', ' ORDER BY required.column_name)
    INTO missing_columns
    FROM (VALUES
      ('retry_at'), ('last_error_code'), ('last_error'), ('last_error_at')
    ) AS required(column_name)
    WHERE NOT EXISTS (
      SELECT 1 FROM information_schema.columns AS existing
      WHERE existing.table_schema = 'public'
        AND existing.table_name = 'report_schedules'
        AND existing.column_name = required.column_name
    );
    IF missing_columns IS NOT NULL THEN
      RAISE EXCEPTION 'report_schedules quarantine columns are incomplete: %', missing_columns;
    END IF;
  END IF;
  IF EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'reports'
      AND column_name = 'published_revision_hash'
  ) AND NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'reports'
      AND column_name = 'publication_status'
  ) THEN
    RAISE EXCEPTION 'reports publication quarantine columns are incomplete';
  END IF;
END
$preflight$;
SQL
  then
    fail "${EXIT_PREREQUISITE}" "Q314" "Database schema cannot satisfy the quarantine contract"
  fi
  printf 'QUARANTINE_PREFLIGHT=passed\n'
  if [[ -n "${DATABASE_CONTAINER}" ]]; then
    printf 'QUARANTINE_DATABASE_TARGET=isolated_container\n'
  else
    printf 'QUARANTINE_DATABASE_TARGET=compose_database\n'
  fi
}


apply_quarantine() {
  local archive_checksum audit_id
  archive_checksum="$(archive_checksum)" \
    || fail "${EXIT_APPLY}" "Q501" "Recovery manifest validation failed"
  audit_id="$(python3 -c 'import uuid; print(uuid.uuid4())')" \
    || fail "${EXIT_APPLY}" "Q502" "Audit identifier generation failed"

  if ! run_psql_with_restore_context "${archive_checksum}" "${audit_id}" >/dev/null <<'SQL'
BEGIN;
SELECT pg_advisory_xact_lock(721304819352680117);
SELECT set_config('threatlens.restore_checksum', :'restore_checksum', true);
SELECT set_config('threatlens.restore_audit_id', :'audit_id', true);

DO $quarantine$
DECLARE
  affected_users bigint := 0;
  revoked_api_tokens bigint := 0;
  revoked_receiver_credentials bigint := 0;
  retired_publication_consumers bigint := 0;
  withdrawn_indicator_publications bigint := 0;
  consumers_with_new_withdrawals bigint := 0;
  rekeyed_publication_changes bigint := 0;
  revoked_service_account_credentials bigint := 0;
  disabled_service_accounts bigint := 0;
  revoked_sessions bigint := 0;
  removed_passkeys bigint := 0;
  consumed_mfa_challenges bigint := 0;
  disabled_instances bigint := 0;
  disabled_subscriptions bigint := 0;
  disabled_webhooks bigint := 0;
  quarantined_events bigint := 0;
  withdrawn_automation_executions bigint := 0;
  uncertain_automation_executions bigint := 0;
  quarantined_deliveries bigint := 0;
  interrupted_attempts bigint := 0;
  quarantined_legacy_deliveries bigint := 0;
  disabled_feeds bigint := 0;
  disabled_ai_settings bigint := 0;
  disabled_intelligence_settings bigint := 0;
  intelligence_flag text;
  interrupted_ai_tasks bigint := 0;
  interrupted_daily_briefs bigint := 0;
  interrupted_item_enrichments bigint := 0;
  disabled_schedules bigint := 0;
  disabled_report_deliveries bigint := 0;
  preserved_published_delivery_intents bigint := 0;
  interrupted_reports bigint := 0;
  interrupted_report_sections bigint := 0;
  quarantined_alert_evaluations bigint := 0;
  revoked_temporary_elevations bigint := 0;
  cancelled_elevation_requests bigint := 0;
  cancelled_action_approvals bigint := 0;
  quarantined_access_reviews bigint := 0;
  audit_already_recorded boolean := false;
BEGIN
  SELECT EXISTS (
    SELECT 1 FROM audit_logs
    WHERE action = 'system.restore.quarantine'
      AND resource_type = 'postgresql_backup'
      AND resource_id = current_setting('threatlens.restore_checksum')
      AND success IS TRUE
  ) INTO audit_already_recorded;

  UPDATE users
  SET auth_token_version = auth_token_version + 1;
  GET DIAGNOSTICS affected_users = ROW_COUNT;

  UPDATE api_tokens
  SET revoked_at = COALESCE(revoked_at, clock_timestamp())
  WHERE revoked_at IS NULL;
  GET DIAGNOSTICS revoked_api_tokens = ROW_COUNT;

  -- BEGIN MACHINE CREDENTIAL QUARANTINE
  IF to_regclass('public.automation_receiver_credentials') IS NOT NULL THEN
    EXECUTE $sql$UPDATE automation_receiver_credentials
      SET revoked_at = clock_timestamp() WHERE revoked_at IS NULL$sql$;
    GET DIAGNOSTICS revoked_receiver_credentials = ROW_COUNT;
  END IF;
  -- END MACHINE CREDENTIAL QUARANTINE

  IF to_regclass('public.service_account_credentials') IS NOT NULL THEN
    EXECUTE $sql$UPDATE service_account_credentials
      SET revoked_at = COALESCE(revoked_at, clock_timestamp())
      WHERE revoked_at IS NULL$sql$;
    GET DIAGNOSTICS revoked_service_account_credentials = ROW_COUNT;
  END IF;

  IF to_regclass('public.service_accounts') IS NOT NULL THEN
    EXECUTE $sql$UPDATE service_accounts
      SET is_active = false,
          disabled_at = COALESCE(disabled_at, clock_timestamp()),
          revision = revision + 1
      WHERE is_active IS TRUE$sql$;
    GET DIAGNOSTICS disabled_service_accounts = ROW_COUNT;
  END IF;

  IF to_regclass('public.user_passkeys') IS NOT NULL THEN
    EXECUTE 'DELETE FROM public.user_passkeys';
    GET DIAGNOSTICS removed_passkeys = ROW_COUNT;
  END IF;

  IF to_regclass('public.auth_sessions') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'auth_sessions'
        AND column_name = 'revoked_reason'
    ) THEN
      EXECUTE $sql$UPDATE auth_sessions
        SET revoked_at = COALESCE(revoked_at, clock_timestamp()),
            revoked_reason = COALESCE(revoked_reason, 'restore_quarantine')
        WHERE revoked_at IS NULL$sql$;
    ELSE
      EXECUTE 'UPDATE auth_sessions SET revoked_at = COALESCE(revoked_at, clock_timestamp()) WHERE revoked_at IS NULL';
    END IF;
    GET DIAGNOSTICS revoked_sessions = ROW_COUNT;
  END IF;

  IF to_regclass('public.mfa_login_challenges') IS NOT NULL THEN
    EXECUTE $sql$UPDATE mfa_login_challenges
      SET consumed_at = COALESCE(consumed_at, clock_timestamp())
      WHERE consumed_at IS NULL$sql$;
    GET DIAGNOSTICS consumed_mfa_challenges = ROW_COUNT;
  END IF;

  IF to_regclass('public.temporary_elevations') IS NOT NULL THEN
    EXECUTE $sql$UPDATE temporary_elevations
      SET status = 'revoked', closed_by_user_id = NULL,
          closed_by_principal_type = 'system', closed_by_email_snapshot = NULL,
          closed_at = clock_timestamp(),
          close_reason = 'restore_quarantine', revision = revision + 1,
          updated_at = clock_timestamp()
      WHERE status = 'approved'$sql$;
    GET DIAGNOSTICS revoked_temporary_elevations = ROW_COUNT;
    EXECUTE $sql$UPDATE temporary_elevations
      SET status = 'cancelled', closed_by_user_id = NULL,
          closed_by_principal_type = 'system', closed_by_email_snapshot = NULL,
          closed_at = clock_timestamp(),
          close_reason = 'restore_quarantine', revision = revision + 1,
          updated_at = clock_timestamp()
      WHERE status = 'pending'$sql$;
    GET DIAGNOSTICS cancelled_elevation_requests = ROW_COUNT;
    IF revoked_temporary_elevations > 0
       AND to_regclass('public.iam_policy_state') IS NOT NULL THEN
      EXECUTE 'UPDATE iam_policy_state SET revision = revision + 1, updated_at = clock_timestamp() WHERE id = 1';
    END IF;
  END IF;

  IF to_regclass('public.action_approval_requests') IS NOT NULL THEN
    EXECUTE $sql$UPDATE action_approval_requests
      SET status = 'cancelled', cancelled_by_user_id = NULL,
          cancelled_by_principal_type = 'system',
          cancelled_by_email_snapshot = NULL,
          cancelled_from_status = status,
          cancelled_at = statement_timestamp(),
          cancel_reason = 'restore_quarantine', revision = revision + 1,
          updated_at = statement_timestamp()
      WHERE status IN ('pending', 'approved')
        AND expires_at > statement_timestamp()$sql$;
    GET DIAGNOSTICS cancelled_action_approvals = ROW_COUNT;
  END IF;

  IF to_regclass('public.access_review_campaigns') IS NOT NULL THEN
    EXECUTE $sql$UPDATE access_review_campaigns
      SET status = 'quarantined', quarantined_by_user_id = NULL,
          quarantined_by_principal_type = 'system',
          quarantined_by_email_snapshot = NULL,
          quarantined_at = statement_timestamp(),
          quarantine_reason = 'restore_quarantine', revision = revision + 1,
          updated_at = statement_timestamp()
      WHERE status IN ('open', 'closed', 'applying')$sql$;
    GET DIAGNOSTICS quarantined_access_reviews = ROW_COUNT;
  END IF;

  IF to_regclass('public.integration_instances') IS NOT NULL THEN
    EXECUTE $sql$UPDATE integration_instances
      SET enabled = false,
          last_error_at = clock_timestamp(),
          last_error = 'Quarantined after disaster recovery restore.'
      WHERE enabled IS TRUE$sql$;
    GET DIAGNOSTICS disabled_instances = ROW_COUNT;
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'integration_instances'
        AND column_name = 'circuit_state'
    ) THEN
      EXECUTE $sql$UPDATE integration_instances
        SET circuit_state = 'open', circuit_open_until = NULL
        WHERE circuit_state <> 'open' OR circuit_open_until IS NOT NULL$sql$;
    END IF;
  END IF;

  IF to_regclass('public.integration_subscriptions') IS NOT NULL THEN
    EXECUTE 'UPDATE integration_subscriptions SET enabled = false WHERE enabled IS TRUE';
    GET DIAGNOSTICS disabled_subscriptions = ROW_COUNT;
  END IF;

  IF to_regclass('public.notification_webhooks') IS NOT NULL THEN
    EXECUTE 'UPDATE notification_webhooks SET enabled = false WHERE enabled IS TRUE';
    GET DIAGNOSTICS disabled_webhooks = ROW_COUNT;
  END IF;

  -- BEGIN AUTOMATION RECEIPT QUARANTINE
  IF to_regclass('public.automation_policy_updates') IS NOT NULL THEN
    -- Numeric revisions may roll back. Rotate acknowledgement identities, not
    -- stable execution/action identities, including retained terminal history.
    EXECUTE 'UPDATE automation_policy_updates SET id = gen_random_uuid()';
  END IF;
  IF to_regclass('public.automation_executions') IS NOT NULL THEN
    -- A restored database cannot prove the current state of a remote job.
    -- Terminal receipts remain immutable history. No remote work is relaunched.
    EXECUTE $sql$UPDATE automation_executions
      SET status = 'unknown', updated_at = clock_timestamp()
      WHERE status NOT IN ('completed', 'failed', 'unknown')$sql$;
    GET DIAGNOSTICS uncertain_automation_executions = ROW_COUNT;
    -- Fresh UUIDs prevent pre-restore ACKs from acknowledging this withdrawal,
    -- even when the restored revision counter is behind the remote receiver.
    EXECUTE $sql$WITH withdrawn AS (
      UPDATE automation_executions
      SET policy_state = 'withdrawn', policy_revision = policy_revision + 1,
          updated_at = clock_timestamp()
      WHERE policy_state = 'current'
      RETURNING id, policy_revision
    ) INSERT INTO automation_policy_updates
      (id, execution_id, revision, event_type, reason)
      SELECT gen_random_uuid(), id, policy_revision, 'intel.withdrawn',
        'Disaster recovery restored an earlier state; stop using this action and reconcile the existing remote job.'
      FROM withdrawn$sql$;
    GET DIAGNOSTICS withdrawn_automation_executions = ROW_COUNT;
  END IF;
  -- END AUTOMATION RECEIPT QUARANTINE

  -- BEGIN PUBLICATION QUARANTINE
  IF to_regclass('public.indicator_publications') IS NOT NULL THEN
    -- Export serializers read each indicator, not just the publication status.
    -- Keep exact approved evidence and identities, but withdraw its authority.
    EXECUTE $sql$UPDATE indicator_publications AS publication
      SET snapshot_json = jsonb_set(
            jsonb_set(publication.snapshot_json::jsonb, '{indicators}', (
              SELECT COALESCE(jsonb_agg(
                CASE WHEN COALESCE(entry->>'withdrawn_at', '') <> '' THEN entry
                  ELSE entry || jsonb_build_object(
                    'withdrawn_at', statement_timestamp(),
                    'withdrawal_reason', 'restore_quarantine') END ORDER BY ordinal
              ), '[]'::jsonb)
              FROM jsonb_array_elements(publication.snapshot_json::jsonb->'indicators')
                WITH ORDINALITY AS entries(entry, ordinal)
            )), '{misp_timestamp}', to_jsonb(GREATEST(
              floor(extract(epoch FROM statement_timestamp()))::bigint,
              COALESCE((publication.snapshot_json->>'misp_timestamp')::bigint, 0) + 1
            ))),
          status = 'withdrawn', revision = revision + 1,
          withdrawn_count = jsonb_array_length(publication.snapshot_json::jsonb->'indicators'),
          updated_at = statement_timestamp()
      WHERE status <> 'withdrawn' OR EXISTS (
        SELECT 1 FROM jsonb_array_elements(publication.snapshot_json::jsonb->'indicators') AS entry
        WHERE COALESCE(entry->>'withdrawn_at', '') = ''
      )$sql$;
    GET DIAGNOSTICS withdrawn_indicator_publications = ROW_COUNT;
  END IF;
  IF to_regclass('public.publication_consumers') IS NOT NULL THEN
    EXECUTE $sql$UPDATE publication_consumers
      SET revoked_at = COALESCE(revoked_at, statement_timestamp()),
          retired_at = COALESCE(retired_at, statement_timestamp()),
          generation = CASE WHEN generation < 2147483647 THEN generation + 1 ELSE 1 END$sql$;
    GET DIAGNOSTICS retired_publication_consumers = ROW_COUNT;
    -- The generation is a paging hint, not the restore replay fence. A later
    -- database state may already have used this number. Fresh UUIDs invalidate
    -- every pre-restore ACK, including ACKs for already-withdrawn subscriptions.
    EXECUTE 'UPDATE publication_changes SET id = gen_random_uuid()';
    GET DIAGNOSTICS rekeyed_publication_changes = ROW_COUNT;
    EXECUTE $sql$WITH withdrawn AS (
      UPDATE publication_subscriptions AS subscription
      SET withdrawn_at = statement_timestamp(), last_revision = publication.revision
      FROM indicator_publications AS publication
      WHERE publication.id = subscription.publication_id
        AND subscription.withdrawn_at IS NULL
      RETURNING subscription.consumer_id, subscription.publication_id, subscription.last_revision
    ), numbered AS (
      SELECT withdrawn.*, consumer.sequence + row_number() OVER (
        PARTITION BY withdrawn.consumer_id ORDER BY withdrawn.publication_id
      ) AS next_sequence
      FROM withdrawn JOIN publication_consumers AS consumer ON consumer.id = withdrawn.consumer_id
    ), inserted AS (
      INSERT INTO publication_changes (id, consumer_id, sequence, publication_id, revision, kind)
      SELECT gen_random_uuid(), consumer_id, next_sequence, publication_id, last_revision, 'withdrawn'
      FROM numbered RETURNING consumer_id, sequence
    ) UPDATE publication_consumers AS consumer
      SET sequence = latest.sequence
      FROM (SELECT consumer_id, max(sequence) AS sequence FROM inserted GROUP BY consumer_id) AS latest
      WHERE consumer.id = latest.consumer_id$sql$;
    GET DIAGNOSTICS consumers_with_new_withdrawals = ROW_COUNT;
  END IF;
  -- END PUBLICATION QUARANTINE

  IF to_regclass('public.integration_events') IS NOT NULL THEN
    EXECUTE $sql$UPDATE integration_events
      SET routing_state = 'dead_letter', claimed_at = NULL,
          last_error = 'Quarantined after disaster recovery restore.'
      WHERE routing_state IN ('pending', 'routing', 'failed')$sql$;
    GET DIAGNOSTICS quarantined_events = ROW_COUNT;
  END IF;

  IF to_regclass('public.integration_deliveries') IS NOT NULL THEN
    EXECUTE $sql$UPDATE integration_deliveries
      SET state = 'dead_letter', claimed_at = NULL, not_before = NULL,
          completed_at = COALESCE(completed_at, clock_timestamp()),
          dead_lettered_at = COALESCE(dead_lettered_at, clock_timestamp()),
          last_error_code = 'restore_quarantine',
          last_error_message = 'Quarantined after disaster recovery restore.',
          last_error_retryable = false
      WHERE state IN ('pending', 'sending', 'retry_wait')$sql$;
    GET DIAGNOSTICS quarantined_deliveries = ROW_COUNT;
  END IF;

  IF to_regclass('public.integration_attempts') IS NOT NULL THEN
    EXECUTE $sql$UPDATE integration_attempts
      SET status = 'interrupted', finished_at = COALESCE(finished_at, clock_timestamp()),
          error_code = 'restore_quarantine',
          error_message = 'Interrupted by disaster recovery restore.', retryable = false
      WHERE status = 'running'$sql$;
    GET DIAGNOSTICS interrupted_attempts = ROW_COUNT;
  END IF;

  IF to_regclass('public.notification_webhook_deliveries') IS NOT NULL AND EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'notification_webhook_deliveries'
      AND column_name = 'delivery_state'
  ) THEN
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'notification_webhook_deliveries'
        AND column_name = 'not_before'
    ) THEN
      EXECUTE $sql$UPDATE notification_webhook_deliveries
        SET delivery_state = 'failed', success = false, claimed_at = NULL,
            not_before = NULL, error = 'Quarantined after disaster recovery restore.'
        WHERE delivery_state IN ('pending', 'sending', 'retry_wait')$sql$;
    ELSE
      EXECUTE $sql$UPDATE notification_webhook_deliveries
        SET delivery_state = 'failed', success = false, claimed_at = NULL,
            error = 'Quarantined after disaster recovery restore.'
        WHERE delivery_state IN ('pending', 'sending', 'retry_wait')$sql$;
    END IF;
    GET DIAGNOSTICS quarantined_legacy_deliveries = ROW_COUNT;
  END IF;

  IF to_regclass('public.feeds') IS NOT NULL THEN
    EXECUTE $sql$UPDATE feeds
      SET enabled = false, next_fetch_at = NULL, dispatch_claimed_at = NULL,
          dispatch_backoff_until = NULL, fetch_fence = fetch_fence + 1,
          last_error = 'Disabled after disaster recovery restore.'
      WHERE enabled IS TRUE OR next_fetch_at IS NOT NULL
         OR dispatch_claimed_at IS NOT NULL OR dispatch_backoff_until IS NOT NULL$sql$;
    GET DIAGNOSTICS disabled_feeds = ROW_COUNT;
  END IF;

  IF to_regclass('public.ai_settings') IS NOT NULL THEN
    EXECUTE $sql$UPDATE ai_settings
      SET summary_enabled = false, relevance_enabled = false,
          daily_brief_enabled = false, reporting_enabled = false,
          auto_enrich_new_items = false
      WHERE summary_enabled IS TRUE OR relevance_enabled IS TRUE
         OR daily_brief_enabled IS TRUE OR reporting_enabled IS TRUE
         OR auto_enrich_new_items IS TRUE$sql$;
    GET DIAGNOSTICS disabled_ai_settings = ROW_COUNT;
    -- Keep restoring older archives possible while disabling new opt-in work
    -- whenever its columns exist. These identifiers are a fixed internal list.
    FOREACH intelligence_flag IN ARRAY ARRAY['structured_extraction_enabled', 'hunt_suggestions_enabled'] LOOP
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_schema = 'public' AND table_name = 'ai_settings'
                   AND column_name = intelligence_flag) THEN
        EXECUTE format('UPDATE ai_settings SET %I = false WHERE %I IS TRUE', intelligence_flag, intelligence_flag);
        GET DIAGNOSTICS disabled_intelligence_settings = ROW_COUNT;
        disabled_ai_settings := GREATEST(disabled_ai_settings, disabled_intelligence_settings);
      END IF;
    END LOOP;
  END IF;

  IF to_regclass('public.ai_task_runs') IS NOT NULL THEN
    EXECUTE $sql$UPDATE ai_task_runs
      SET status = 'error', reason = 'restore_quarantine',
          error = 'Interrupted by disaster recovery restore.',
          finished_at = COALESCE(finished_at, clock_timestamp()),
          dispatch_next_attempt_at = NULL, dispatch_claim_token = NULL,
          dispatch_claim_expires_at = NULL
      WHERE status IN ('queued', 'running')$sql$;
    GET DIAGNOSTICS interrupted_ai_tasks = ROW_COUNT;
  END IF;

  IF to_regclass('public.research_runs') IS NOT NULL THEN
    EXECUTE $sql$UPDATE research_runs SET status = 'blocked', cancel_requested = true,
      error_code = 'restore_quarantine', revision = revision + 1, updated_at = clock_timestamp()
      WHERE status IN ('queued', 'running')$sql$;
  END IF;
  IF to_regclass('public.research_steps') IS NOT NULL THEN
    EXECUTE $sql$UPDATE research_steps AS step SET status = 'blocked', error_code = 'restore_quarantine'
      FROM research_runs AS run WHERE step.run_id = run.id AND run.error_code = 'restore_quarantine'
      AND step.status IN ('reserved', 'planned', 'running')$sql$;
  END IF;
  IF to_regclass('public.research_connectors') IS NOT NULL THEN
    EXECUTE $sql$UPDATE research_connectors SET enabled = false,
      credential_encrypted = NULL, revision = revision + 1$sql$;
  END IF;
  IF to_regclass('public.research_connector_tools') IS NOT NULL THEN
    EXECUTE $sql$UPDATE research_connector_tools SET approved = false,
      approval_revision = approval_revision + 1$sql$;
  END IF;
  IF to_regclass('public.ai_workflow_dispatches') IS NOT NULL THEN
    EXECUTE $sql$UPDATE ai_workflow_dispatches SET state = 'complete'
      WHERE state <> 'complete'$sql$;
  END IF;

  IF to_regclass('public.ai_daily_briefs') IS NOT NULL THEN
    EXECUTE $sql$UPDATE ai_daily_briefs
      SET status = 'error', error = 'Interrupted by disaster recovery restore.'
      WHERE status = 'pending'$sql$;
    GET DIAGNOSTICS interrupted_daily_briefs = ROW_COUNT;
  END IF;

  IF to_regclass('public.item_ai_enrichments') IS NOT NULL THEN
    EXECUTE $sql$UPDATE item_ai_enrichments
      SET status = 'error', error = 'Interrupted by disaster recovery restore.'
      WHERE status = 'pending'$sql$;
    GET DIAGNOSTICS interrupted_item_enrichments = ROW_COUNT;
  END IF;

  IF to_regclass('public.report_schedules') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'report_schedules'
        AND column_name = 'failure_state'
    ) THEN
      EXECUTE $sql$UPDATE report_schedules
        SET enabled = false, delivery_enabled = false, next_run_at = NULL,
            retry_at = NULL, failure_state = 'quarantined',
            last_error_code = 'restore_quarantine',
            last_error = 'Quarantined after disaster recovery restore.',
            last_error_at = clock_timestamp()
        WHERE enabled IS TRUE OR delivery_enabled IS TRUE
           OR failure_state <> 'quarantined' OR next_run_at IS NOT NULL OR retry_at IS NOT NULL$sql$;
    ELSE
      EXECUTE $sql$UPDATE report_schedules
        SET enabled = false, delivery_enabled = false, next_run_at = NULL
        WHERE enabled IS TRUE OR delivery_enabled IS TRUE OR next_run_at IS NOT NULL$sql$;
    END IF;
    GET DIAGNOSTICS disabled_schedules = ROW_COUNT;
  END IF;

  IF to_regclass('public.reports') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'reports'
        AND column_name = 'published_revision_hash'
    ) THEN
      -- Delivery intent is part of the approved revision. Preserve completed
      -- publications; disabled integrations and terminal outboxes suppress sends.
      EXECUTE $sql$SELECT count(*) FROM reports
        WHERE delivery_requested IS TRUE AND status = 'ready'
          AND publication_status = 'published' AND published_revision_hash IS NOT NULL$sql$
        INTO preserved_published_delivery_intents;
      EXECUTE $sql$UPDATE reports SET delivery_requested = false
        WHERE delivery_requested IS TRUE AND (
          status = 'ready' AND publication_status = 'published'
          AND published_revision_hash IS NOT NULL) IS NOT TRUE$sql$;
    ELSE
      EXECUTE 'UPDATE reports SET delivery_requested = false WHERE delivery_requested IS TRUE';
    END IF;
    GET DIAGNOSTICS disabled_report_deliveries = ROW_COUNT;
    EXECUTE $sql$UPDATE reports
      SET status = 'error', generation_stage = 'failed',
          generation_lease_token = NULL, generation_lease_expires_at = NULL,
          error_code = 'restore_quarantine',
          error = 'Interrupted by disaster recovery restore.',
          delivery_requested = false
      WHERE status IN ('queued', 'running')$sql$;
    GET DIAGNOSTICS interrupted_reports = ROW_COUNT;
  END IF;

  IF to_regclass('public.report_sections') IS NOT NULL THEN
    EXECUTE $sql$UPDATE report_sections
      SET status = 'error', error = 'Interrupted by disaster recovery restore.'
      WHERE status IN ('pending', 'running', 'generating')$sql$;
    GET DIAGNOSTICS interrupted_report_sections = ROW_COUNT;
  END IF;

  IF to_regclass('public.alert_evaluation_requests') IS NOT NULL THEN
    EXECUTE $sql$UPDATE alert_evaluation_requests
      SET state = 'dead_letter', dispatch_claimed_at = NULL, claimed_at = NULL,
          lease_token = NULL, lease_expires_at = NULL,
          completed_at = COALESCE(completed_at, clock_timestamp()),
          last_error_code = 'restore_quarantine',
          last_error_message = 'Interrupted by disaster recovery restore.'
      WHERE state IN ('pending', 'processing', 'retry_wait')$sql$;
    GET DIAGNOSTICS quarantined_alert_evaluations = ROW_COUNT;
  END IF;

  INSERT INTO audit_logs (
    id, actor_user_id, action, resource_type, resource_id, success, metadata_json
  )
  VALUES (
    current_setting('threatlens.restore_audit_id')::uuid,
    NULL,
    CASE
      WHEN audit_already_recorded THEN 'system.restore.quarantine.reapply'
      ELSE 'system.restore.quarantine'
    END,
    'postgresql_backup',
    current_setting('threatlens.restore_checksum'),
    true,
    jsonb_build_object(
      'schema_version', 1,
      'source', 'host-recovery-hook',
      'reapplied', audit_already_recorded,
      'affected_users', affected_users,
      'revoked_api_tokens', revoked_api_tokens,
      'revoked_receiver_credentials', revoked_receiver_credentials,
      'retired_publication_consumers', retired_publication_consumers,
      'withdrawn_indicator_publications', withdrawn_indicator_publications,
      'consumers_with_new_withdrawals', consumers_with_new_withdrawals,
      'rekeyed_publication_changes', rekeyed_publication_changes,
      'revoked_service_account_credentials', revoked_service_account_credentials,
      'disabled_service_accounts', disabled_service_accounts,
      'revoked_sessions', revoked_sessions,
      'removed_passkeys', removed_passkeys,
      'consumed_mfa_challenges', consumed_mfa_challenges,
      'disabled_instances', disabled_instances,
      'disabled_subscriptions', disabled_subscriptions,
      'disabled_webhooks', disabled_webhooks,
      'quarantined_events', quarantined_events,
      'withdrawn_automation_executions', withdrawn_automation_executions,
      'uncertain_automation_executions', uncertain_automation_executions,
      'quarantined_deliveries', quarantined_deliveries,
      'interrupted_attempts', interrupted_attempts,
      'quarantined_legacy_deliveries', quarantined_legacy_deliveries,
      'disabled_feeds', disabled_feeds,
      'disabled_ai_settings', disabled_ai_settings,
      'interrupted_ai_tasks', interrupted_ai_tasks,
      'interrupted_daily_briefs', interrupted_daily_briefs,
      'interrupted_item_enrichments', interrupted_item_enrichments,
      'disabled_schedules', disabled_schedules,
      'disabled_report_deliveries', disabled_report_deliveries,
      'preserved_published_delivery_intents', preserved_published_delivery_intents,
      'interrupted_reports', interrupted_reports,
      'interrupted_report_sections', interrupted_report_sections,
      'quarantined_alert_evaluations', quarantined_alert_evaluations,
      'revoked_temporary_elevations', revoked_temporary_elevations,
      'cancelled_elevation_requests', cancelled_elevation_requests,
      'cancelled_action_approvals', cancelled_action_approvals,
      'quarantined_access_reviews', quarantined_access_reviews
    )
  );
END
$quarantine$;
COMMIT;
SQL
  then
    fail "${EXIT_APPLY}" "Q503" "Transactional credential revocation and outbound quarantine failed"
  fi
  printf 'QUARANTINE_APPLY=completed\n'
}


verify_quarantine() {
  local archive_checksum
  archive_checksum="$(archive_checksum)" \
    || fail "${EXIT_VERIFY}" "Q601" "Recovery manifest validation failed"
  if ! run_psql_with_restore_context "${archive_checksum}" >/dev/null <<'SQL'
SELECT set_config('threatlens.restore_checksum', :'restore_checksum', false);
DO $verify$
DECLARE
  requested_report_deliveries boolean;
  intelligence_flag text;
  intelligence_enabled boolean;
BEGIN
  IF EXISTS (SELECT 1 FROM api_tokens WHERE revoked_at IS NULL) THEN
    RAISE EXCEPTION 'active API tokens remain after restore quarantine';
  END IF;
  IF to_regclass('public.automation_receiver_credentials') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM automation_receiver_credentials WHERE revoked_at IS NULL) THEN
      RAISE EXCEPTION 'active receiver credentials remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.publication_consumers') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM publication_consumers WHERE revoked_at IS NULL OR retired_at IS NULL)
       OR EXISTS (SELECT 1 FROM publication_subscriptions WHERE withdrawn_at IS NULL) THEN
      RAISE EXCEPTION 'active publication distribution remains after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.indicator_publications') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM indicator_publications AS publication
      WHERE status <> 'withdrawn'
        OR withdrawn_count <> jsonb_array_length(publication.snapshot_json::jsonb->'indicators')
        OR EXISTS (
          SELECT 1 FROM jsonb_array_elements(publication.snapshot_json::jsonb->'indicators') AS entry
          WHERE COALESCE(entry->>'withdrawn_at', '') = ''
        )) THEN
      RAISE EXCEPTION 'active reviewed publication indicators remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.service_account_credentials') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM service_account_credentials WHERE revoked_at IS NULL
    ) THEN
      RAISE EXCEPTION 'active service-account credentials remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.service_accounts') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM service_accounts WHERE is_active IS TRUE) THEN
      RAISE EXCEPTION 'active service accounts remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.user_passkeys') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM public.user_passkeys) THEN
      RAISE EXCEPTION 'passkeys remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.auth_sessions') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM auth_sessions WHERE revoked_at IS NULL) THEN
      RAISE EXCEPTION 'active browser sessions remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.temporary_elevations') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM temporary_elevations WHERE status IN ('pending', 'approved')
    ) THEN
      RAISE EXCEPTION 'pending or active temporary elevations remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.action_approval_requests') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM action_approval_requests
      WHERE status IN ('pending', 'approved')
        AND expires_at > clock_timestamp()
    ) THEN
      RAISE EXCEPTION 'actionable sensitive-action approvals remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.access_review_campaigns') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM access_review_campaigns
      WHERE status IN ('open', 'closed', 'applying')
    ) THEN
      RAISE EXCEPTION 'actionable access-review campaigns remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.feeds') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM feeds
      WHERE enabled IS TRUE OR next_fetch_at IS NOT NULL
         OR dispatch_claimed_at IS NOT NULL OR dispatch_backoff_until IS NOT NULL
    ) THEN
      RAISE EXCEPTION 'scheduler-eligible feeds remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.ai_settings') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM ai_settings
      WHERE summary_enabled IS TRUE OR relevance_enabled IS TRUE
         OR daily_brief_enabled IS TRUE OR reporting_enabled IS TRUE
         OR auto_enrich_new_items IS TRUE
    ) THEN
      RAISE EXCEPTION 'enabled AI automation remains after restore quarantine';
    END IF;
    FOREACH intelligence_flag IN ARRAY ARRAY['structured_extraction_enabled', 'hunt_suggestions_enabled'] LOOP
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_schema = 'public' AND table_name = 'ai_settings'
                   AND column_name = intelligence_flag) THEN
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM ai_settings WHERE %I IS TRUE)', intelligence_flag)
          INTO intelligence_enabled;
        IF intelligence_enabled THEN
          RAISE EXCEPTION 'enabled article/team intelligence remains after restore quarantine';
        END IF;
      END IF;
    END LOOP;
  END IF;
  IF to_regclass('public.research_runs') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM research_runs WHERE status IN ('queued', 'running')) THEN
      RAISE EXCEPTION 'active research runs remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.research_steps') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM research_steps AS step JOIN research_runs AS run ON run.id = step.run_id
      WHERE run.error_code = 'restore_quarantine' AND step.status IN ('reserved', 'planned', 'running')) THEN
      RAISE EXCEPTION 'active research steps remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.research_connectors') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM research_connectors WHERE enabled OR credential_encrypted IS NOT NULL) THEN
      RAISE EXCEPTION 'enabled research connections or credentials remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.research_connector_tools') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM research_connector_tools WHERE approved) THEN
      RAISE EXCEPTION 'approved external research tools remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.ai_workflow_dispatches') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM ai_workflow_dispatches WHERE state <> 'complete') THEN
      RAISE EXCEPTION 'active AI workflow dispatches remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.ai_task_runs') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM ai_task_runs WHERE status IN ('queued', 'running')) THEN
      RAISE EXCEPTION 'active AI task runs remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.ai_daily_briefs') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM ai_daily_briefs WHERE status = 'pending') THEN
      RAISE EXCEPTION 'pending AI daily briefs remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.item_ai_enrichments') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM item_ai_enrichments WHERE status = 'pending') THEN
      RAISE EXCEPTION 'pending AI enrichments remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.mfa_login_challenges') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM mfa_login_challenges WHERE consumed_at IS NULL) THEN
      RAISE EXCEPTION 'active MFA login challenges remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.integration_instances') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM integration_instances WHERE enabled IS TRUE) THEN
      RAISE EXCEPTION 'enabled integration instances remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.integration_subscriptions') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM integration_subscriptions WHERE enabled IS TRUE) THEN
      RAISE EXCEPTION 'enabled integration subscriptions remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.notification_webhooks') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM notification_webhooks WHERE enabled IS TRUE) THEN
      RAISE EXCEPTION 'enabled legacy webhooks remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.automation_executions') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM automation_executions
               WHERE policy_state = 'current' OR status NOT IN ('unknown', 'completed', 'failed')) THEN
      RAISE EXCEPTION 'active or apparently current external automation remains after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.integration_events') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM integration_events WHERE routing_state IN ('pending', 'routing', 'failed')) THEN
      RAISE EXCEPTION 'routable integration events remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.integration_deliveries') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM integration_deliveries WHERE state IN ('pending', 'sending', 'retry_wait')) THEN
      RAISE EXCEPTION 'sendable integration deliveries remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.integration_attempts') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM integration_attempts WHERE status = 'running') THEN
      RAISE EXCEPTION 'running integration attempts remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.notification_webhook_deliveries') IS NOT NULL AND EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'notification_webhook_deliveries'
      AND column_name = 'delivery_state'
  ) THEN
    IF EXISTS (
      SELECT 1 FROM notification_webhook_deliveries
      WHERE delivery_state IN ('pending', 'sending', 'retry_wait')
    ) THEN
      RAISE EXCEPTION 'sendable legacy webhook deliveries remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.report_schedules') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM report_schedules WHERE enabled IS TRUE OR delivery_enabled IS TRUE) THEN
      RAISE EXCEPTION 'enabled report schedules remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.reports') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM information_schema.columns
      WHERE table_schema = 'public' AND table_name = 'reports'
        AND column_name = 'published_revision_hash'
    ) THEN
      EXECUTE $sql$SELECT EXISTS (SELECT 1 FROM reports
        WHERE delivery_requested IS TRUE AND (
          status = 'ready' AND publication_status = 'published'
          AND published_revision_hash IS NOT NULL) IS NOT TRUE)$sql$
        INTO requested_report_deliveries;
    ELSE
      SELECT EXISTS (SELECT 1 FROM reports WHERE delivery_requested IS TRUE)
        INTO requested_report_deliveries;
    END IF;
    IF requested_report_deliveries THEN
      RAISE EXCEPTION 'requested report deliveries remain after restore quarantine';
    END IF;
    IF EXISTS (SELECT 1 FROM reports WHERE status IN ('queued', 'running')) THEN
      RAISE EXCEPTION 'active report generation remains after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.report_sections') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM report_sections WHERE status IN ('pending', 'running', 'generating')
    ) THEN
      RAISE EXCEPTION 'active report sections remain after restore quarantine';
    END IF;
  END IF;
  IF to_regclass('public.alert_evaluation_requests') IS NOT NULL THEN
    IF EXISTS (
      SELECT 1 FROM alert_evaluation_requests
      WHERE state IN ('pending', 'processing', 'retry_wait')
    ) THEN
      RAISE EXCEPTION 'runnable alert evaluations remain after restore quarantine';
    END IF;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM audit_logs
    WHERE action = 'system.restore.quarantine'
      AND resource_type = 'postgresql_backup'
      AND resource_id = current_setting('threatlens.restore_checksum')
      AND success IS TRUE
  ) THEN
    RAISE EXCEPTION 'restore quarantine audit marker is missing';
  END IF;
END
$verify$;
SQL
  then
    fail "${EXIT_VERIFY}" "Q602" "One or more restore quarantine invariants are not satisfied"
  fi
  printf 'QUARANTINE_VERIFY=passed\n'
}


main() {
  (($# == 1)) || fail "${EXIT_USAGE}" "Q203" "Exactly one phase is required"
  local phase="$1"
  initialize "${phase}"
  case "${phase}" in
    preflight) preflight ;;
    apply) apply_quarantine ;;
    verify) verify_quarantine ;;
  esac
}


main "$@"
