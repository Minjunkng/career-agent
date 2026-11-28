# Durable background work

Use the existing PostgreSQL database for source schedules, leases, job versions
and matching outbox events. A separate worker process checks due work. A source
scan claims a ten-minute lease, fetches outside the transaction, and writes
health, inventory and outbox changes atomically. A superseded worker cannot
write results after another process takes its lease. A matching worker uses
the same transaction discipline for dated quotas, reservations and claim
tokens. SQLite is supported for native development and smoke tests.

The single-owner installation uses the existing workspace row to serialize
short writes. Database-backed leases avoid introducing a second state store
or requiring Redis for initial discovery and matching. Loads large enough to
require partitioned queues can revisit the lock granularity.

The career bank uses typed, revisioned records with a shared relational
profile key. Explicit verification is versioned. Changes to approved source
facts return dependent approved claims to drafts. The single owner signs in
with an installation-generated bearer token held in browser memory. The app
binds local ports to loopback. Remote access requires a private HTTPS setup.

Matching uses exact posting quotations, valid verified evidence IDs, a
deterministic requirement score and a separate mandatory eligibility result.
It limits each input to 12,000 description characters and at most twelve
selected evidence records. Daily call reservations and monthly estimated cost
are written before network calls. When returned, provider token counts replace
the estimated reservation. Failed or interrupted requests may retain a charge
reservation because the provider can bill them. No live AI credential is
shared with the frontend or discovery adapters.

Résumé generation selects exact approved claims whose evidence was cited by
the current match. The renderer escapes all claim and profile text and accepts
no raw LaTeX. The compiler uses Tectonic's untrusted and cache-only modes, a
temporary working directory, a reduced environment, and a process timeout.
Validation checks the PDF size, page count and extracted text. A successful
artifact is immutable and stores the exact claims, revisions and hashes.
This native path is for the trusted template. An OS-isolated compiler is
still required before accepting raw LaTeX edits or enabling the production
container document pipeline.
