# Application review and receipts

The review worker stages current résumé artifacts into durable application
records. A snapshot references the immutable PDF and LaTeX, binds their hashes
and the posting/profile revisions, and includes the exact form values when an
adapter has validated them. Manual packages can be revised without modifying
earlier snapshots. Canonical URL comparison removes tracking parameters while
preserving query values that may identify distinct vacancies.
Known hosted ATS posting IDs also identify aliases across the source list and
JobNotifier. Greenhouse's verified board and posting ID cover employer-owned
career URLs. Earlier snapshots retain their original bytes and are checked
using their frozen URL and job version.
Claims and final preflight also look for a matching application that was
already submitted, recorded manually or still has an unresolved send.
The reviewed snapshot retains the canonical employer target and source URL.

Controlled submissions require demo mode, a fixture posting, an explicitly
enabled policy for timeout decisions, and the loopback adapter. Delivery to the
authenticated activity inbox or acceptance by the configured SMTP service
starts a 24-hour UTC window. A required reminder is due two hours before the
deadline. The application may proceed on an exact owner approval without
waiting for that deadline. Missed delivery and overdue attempts outside the
recovery window require review.

An intent is unique per application and snapshot. After form replay, a final
transaction checks pause, authorization, freshness and document integrity
before advancing the intent to sending. A hold or rejection can cancel a
claimed intent. Once sending begins the outcome may be uncertain. Lease
recovery and receipt lookup never issue a second submission. A confirmed
receipt must bind the intent and snapshot hash.

Real job sites currently use manual handoff. Greenhouse's public question
schema can be read before handoff to assemble a private preview from verified
answers and the existing PDF. Required sensitive decisions and unsupported
fields are listed for owner action. Real application actions require a
permitted adapter and standing authorization. The controlled HTTP upload and
receipt protocol is a test integration.
