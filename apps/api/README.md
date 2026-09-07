# API ownership

This directory owns the trusted FastAPI HTTP process, PostgreSQL models/migrations, and API tests.
Prompt 2.1 implements process liveness at `GET /health`, PostgreSQL-backed readiness at `GET
/ready`, typed settings, request correlation, safe structured errors, and the initial
`users`/`repositories`/`agent_runs` persistence schema. Product CRUD, background work, events,
authentication, and external integrations remain deferred to their assigned prompts.

Database transactions are explicit: the scoped session dependency rolls back on exceptions and
closes the session, while route/service code owns successful commits.
