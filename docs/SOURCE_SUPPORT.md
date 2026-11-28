# Source support

| Public source | Discovery | Form preparation | Submission |
| --- | --- | --- | --- |
| Greenhouse | Public Job Board API | Pending | Pending |
| Lever global | Public Postings API | Pending | Pending |
| Lever EU | Public Postings API, fixture-tested | Pending | Pending |
| Ashby | Public Posting API, listed jobs only | Pending | Pending |

Discovery reads the configured public provider host. It does not contact
application endpoints. Board identifiers are validated and hosted URLs are
used only to derive them. Redirects and oversized responses are rejected.
The separate controlled ATS preparation path is restricted to loopback and
does not confer preparation or submission permission on any source above.
Recurring polls default to 60 minutes with a minimum of 15 minutes. Errors
back off and preserve the last good inventory. The worker waits for a complete
validated feed before marking missing jobs closed. Identity is currently
source-scoped, so a vacancy syndicated on different boards can appear twice.

On 2026-11-28, two runs of the independent worker processed 771 Greenhouse and
305 Lever postings in a disposable SQLite database. The second cycle was made
due with a controlled database timestamp to exercise recurrence without a
15-minute delay. The API returned 1,076 unique job IDs. A separate read-only
Ashby smoke test normalized 79 public postings. These are read-only checks
and use no owner profile data.

[Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html) ·
[Lever Postings API](https://github.com/lever/postings-api) ·
[Ashby Public Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api)
