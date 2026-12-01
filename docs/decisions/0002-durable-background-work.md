# Durable background work

Use the existing PostgreSQL database for source schedules, leases, job versions
and matching outbox events. A separate worker process checks due work. A source
scan claims a ten-minute lease, fetches outside the transaction, and writes
health, inventory and outbox changes atomically. A superseded worker cannot
write results after another process takes its lease. A matching worker uses
the same transaction discipline for dated quotas, reservations and claim
tokens. SQLite is supported for native development and smoke tests.

JobNotifier's employer detail cursor advances in the same transaction as
the inventory and source health update. Discovery preserves upstream IDs
and observed geography alongside employer-provided descriptions. A missing
aggregator observation only delists that source observation and holds
downstream work until employer status can be verified.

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
selected evidence records. Matching and explicit owner AI requests reserve
shared and per-task UTC daily and monthly usage together under the workspace
lock. Optional request and spend caps are evaluated before any counter is
updated. The existing quota rows can represent both ledgers without a schema
migration, and a reservation marks which counters must be settled. Provider
token counts replace the estimated reservation once, on the original usage
date. Failed or interrupted requests may retain a charge reservation because
the provider can bill them. Historical shared usage remains in the shared
ledger. Task totals begin when task accounting is installed. No live AI
credential is shared with the frontend or discovery adapters.

Scheduled matching uses the local evidence provider when the connected
provider is unavailable or its quota is exhausted. The assessment records
which provider ran and why the fallback was used. An attempted paid call
keeps its own accounting even when local matching completes the job.

Each paid request acquires a uniquely keyed concurrency lease in the same
transaction as its spend reservation. A shared workspace quota row stores
the active keys and expiry times. Admission removes expired entries and
honors the shared limit when configured. Worker and API callers release
their own slot after a normal return or handled failure. An interrupted
caller has five minutes from admission before its slot can be reused. Lease
expiry and release are independent of usage settlement. A late response can
settle its original spend without releasing a newer slot, and pending costs
survive disconnection or workspace erasure.

Each AI task resolves one model and pair of token rates together. An explicit
task override takes precedence over the matching settings. The original
model and decimal token rates are stored in a new financial reservation.
Settlement uses those rates even across configuration changes. Reservations
written by earlier releases use the calling process's rates, and existing
aggregate usage stays in the shared and per-task ledgers.

Résumé generation selects exact approved claims whose evidence was cited by
the current match. The renderer escapes all claim and profile text and accepts
no raw LaTeX. The compiler uses Tectonic's untrusted and cache-only modes, a
temporary working directory, a reduced environment, and a process timeout.
Validation checks the PDF size, page count and extracted text. A successful
artifact is immutable and stores the exact claims, revisions and hashes.
This native path is for the trusted template. An OS-isolated compiler is
still required before accepting raw LaTeX edits or enabling the production
container document pipeline.
