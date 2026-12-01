# Source support

| Public source | Discovery | Form preparation | Submission |
| --- | --- | --- | --- |
| Greenhouse | Public Job Board API | Local preview from public question schema | Manual handoff |
| Lever global | Public Postings API | Pending | Pending |
| Lever EU | Public Postings API, fixture-tested | Pending | Pending |
| Ashby | Public Posting API, listed jobs only | Pending | Pending |
| SmartRecruiters | Public Posting API, up to 100 active postings per board | Manual handoff | Pending |
| Saved employer page | Owner-supplied JobPosting JSON-LD and board-link suggestions | Manual handoff | Manual handoff |
| Approved employer careers site | Scheduled HTTPS JobPosting reads with optional bounded same-section link scanning | Manual handoff | Manual handoff |
| Approved public BambooHR careers page | Scheduled JavaScript rendering with up to five posting details per scan | Manual handoff | Manual handoff |
| JobNotifier Canada | Public feed, Canada and Canada–US tags, bounded public employer detail checks | Local Greenhouse preview where supported | Manual handoff |

Discovery reads the configured public provider host. It does not contact
application endpoints. Board identifiers are validated and hosted URLs are
used only to derive them. Redirects and oversized responses are rejected.
The separate controlled ATS preparation path is restricted to loopback and
does not confer preparation or submission permission on any source above.
Recurring polls default to 60 minutes with a minimum of 15 minutes. Errors
back off and preserve the last good inventory. The worker waits for a complete
validated feed before marking missing jobs closed. Identity is currently
source-scoped in storage. Discovery groups current observations by matching
employer/requisition ID or normalized posting URL after successful polls.
Application handoff also checks immutable snapshot identities for duplicates.
Publication age, unknown dates, and initial backfill are visible in the
dashboard's automation-readiness status. Owners can enroll several known
public board URLs for one employer from the dashboard.

Saved career pages are import snapshots. The server parses the supplied HTML
locally, retains provenance, and preserves postings omitted in a later import.
The format is [Schema.org JobPosting](https://schema.org/JobPosting).

Recurring page sources require owner confirmation of employer permission.
The adapter connects directly to a checked public address, validates TLS
against the configured hostname, and rejects redirects and non-public or
mixed DNS answers. The worker checks robots rules and bounds response sizes.
The optional linked scan reads the entry page and up to five of its direct
links under the same HTTPS host and path prefix. It rotates the link list
across polls, preserves initial-inventory status during the first pass and
backs off when throttled. The scanner reads structured JobPosting data from
the returned HTML. The optional BambooHR browser reads visible posting details
through a separate networkless Docker service. The relay reads public HTTPS
resources through checked public IP addresses and allows only the selected
tenant's careers paths and the provider's static assets. Rendering rotates
through five detail pages per poll. Absence from a career page does not prove
closure.

JobNotifier imports the complete response for listings tagged `canada` or
`both`. The current feed returns a single page. The adapter also validates
same-endpoint pagination when the feed supplies a next link. The scheduled
worker persists its place across up to 24 recognized employer detail checks
per poll and can reuse current details from an approved employer source.
Listings retain their upstream IDs and source location. Missing employer
details and conflicting Canada eligibility hold preparation. Removal from
JobNotifier leaves employer status unconfirmed.
Recognized public ATS links become persistent suggestions, including on
pages without embedded postings. When the owner enables automatic
enrollment for a page, it can automatically enroll up to 30 recognized
boards in total. Each new board records its source page.
Robots guidance follows the [Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309.html).

On 2026-11-28, two runs of the independent worker processed 771 Greenhouse and
305 Lever postings in a disposable SQLite database. The second cycle was made
due with a controlled database timestamp to exercise recurrence without a
15-minute delay. The API returned 1,076 unique job IDs. A separate read-only
Ashby smoke test normalized 79 public postings. These are read-only checks
and use no owner profile data.

On 2026-11-30 the SmartRecruiters board smoke normalized one posting from
the provider's own public board. The adapter requests listing pages and
details from the documented API host. Incomplete, oversized, and inconsistent
scans preserve the previous inventory.

[Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) ·
[Lever Postings API](https://github.com/lever/postings-api) ·
[Ashby Public Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api) ·
[SmartRecruiters Posting API](https://developers.smartrecruiters.com/docs/posting-api)
