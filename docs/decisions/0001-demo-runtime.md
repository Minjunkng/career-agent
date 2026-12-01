# Demo runtime

The controlled runtime uses the same authenticated dashboard and workflow
as the live dry run. Its synthetic career bank, form portal and receipt
storage are isolated from the owner's working database.

Alembic can run against a disposable SQLite database during native development
and against PostgreSQL in Compose. The synthetic portal exercises approved
answers, exact PDF uploads, review deadlines and submission recovery.

The original standalone assessment endpoint and dashboard sample were
retired when the working application flow became the product focus.
