# Application review and receipts

The review worker stages current résumé artifacts into durable application
records. A snapshot references the immutable PDF and LaTeX, binds their hashes
and the posting/profile revisions, and includes the exact form values when an
adapter has validated them. Manual packages can be revised without modifying
earlier snapshots. Canonical URL comparison removes tracking parameters while
preserving query values that may identify distinct vacancies.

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

Unsupported real job sites go to manual handoff. Real application actions
remain disabled until a permitted adapter passes its release gates. The
controlled HTTP upload and receipt protocol is a test integration.
