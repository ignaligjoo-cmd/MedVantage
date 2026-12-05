# Milestone 5 — Release hardening

- Added PostgreSQL custom-format backup command with archive verification and SHA-256 manifest.
- Added guarded restore command with exact confirmation, checksum validation, optional `--clean`, and an extra production opt-in.
- Added migration `20261205_0004` for account session versions and audit metadata/indexes.
- Added session version to Flask-Login IDs; password change invalidates prior sessions.
- Added self-service password change and 12-character letter/number policy for UI-created accounts.
- Inactive accounts are rejected by the user loader.
- Added admin-only paginated audit log with action/entity/details search.
- Audit entries now record request IP and user-agent metadata when created in a web request.
- Added security response headers, authenticated-page no-store caching, and production configuration guards.
- Updated Railway setup, backup strategy, pre-deploy migration, health check, and recovery drill guidance.
- Added automated hardening and database-tool tests.

## Verification scope

Static source compilation, template parsing, migration graph checks, command help, and ZIP integrity were run in the build environment. Full Flask/PostgreSQL integration tests could not be executed because Flask and its extension packages were not installed and dependency downloads were unavailable in that environment.
