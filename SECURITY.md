# Security scope

This is a **local development and learning demo** with fictional data. The two selectable actors are not accounts and are not authenticated. Actor checks demonstrate ownership rules only: someone who can call the API can select either actor. Do not use it for real bookings, personal data, access control, or money.

The CLI binds to `127.0.0.1`, disables the debugger/reloader, and does not offer a public-host switch. The Flask development server is not a production deployment. Do not publish it through a tunnel or expose its port. The repository is public; running the app does not create a public service.

## Implemented boundaries

- SQLite uniqueness constraints and atomic transactions protect the demonstrated booking invariants.
- SQL values use parameters. JSON fields and request size are bounded.
- Only predefined slots and two fictional actors are accepted.
- Browser writes use same-origin JSON requests; CORS is not enabled. Unexpected Host/Origin values are rejected.
- HTML/JavaScript/CSS are served locally, with a restrictive content security policy. API text is rendered as text, not interpreted as markup.
- Data files, local environments and credentials are excluded from Git.
- GitHub workflow actions are pinned to commit IDs and ordinary CI has read-only repository permissions. Security-analysis upload permission is confined to its job. Workflows run on code changes, not a recurring schedule.

## Deliberate limitations

There is no authentication, account recovery, production rate limiting, user isolation, retention policy, backup system or production hosting configuration. Local callers can make and cancel fictional bookings under either actor. SQLite serializes writers; this is not a distributed scheduling service or a throughput benchmark. The model uses predefined one-hour slots, not arbitrary time ranges. A retry key is a deduplication key, not a secret or an authorization token.

Keep the database on a local filesystem. Do not place it on a shared network drive or run multiple independent copies with different databases while expecting global uniqueness. Stop the local app before backing up its database, including any SQLite WAL files, or use SQLite's backup API.

## Reporting

For a security concern, use this repository's **Security → Report a vulnerability** option when available. Do not post credentials or personal data in public issues. If that private option is unavailable, post a minimal issue asking for a private contact without describing sensitive details.

Passing tests or a clean advisory scan does not prove the absence of vulnerabilities.
