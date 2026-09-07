# API database migrations

Alembic owns the PostgreSQL schema history for `apps/api`. Set `DATABASE_URL` to an explicit
PostgreSQL database before invoking migration commands. Shared revisions are append-only.

Prompt 7.1 adds revision `20260904_0010` after `20260904_0009`. It creates bounded immutable
`review_artifacts` and append-only `approvals`, identity/uniqueness/version/digest constraints,
foreign keys and update/delete rejection triggers. Downgrade drops these two tables and their
trigger function; it remains an explicit operator/test action that discards review/decision history.
The normal verification gate never migrates a database. `npm run verify:db` requires the existing
guarded disposable database and reset opt-in; see [review evidence](../../../docs/REVIEW.md).

Prompt 7.2 adds `20260904_0011` after 0010: one `pull_request_records` row per run with durable
intent/confirmed progress, immutable approval/artifact/target identity and confirmed GitHub IDs.
Unique run, repository/head, repository/PR and actor/key constraints protect reconciliation.
Its update/delete trigger protects fixed identity and already confirmed tree/commit/PR fields.
Downgrade drops this table/function only under the existing explicit operator/test discipline.
Verification uses a disposable database; see [publication evidence](../../../docs/PUBLICATION.md).
