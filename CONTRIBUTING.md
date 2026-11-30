# Contributing

Read [the repository instructions](AGENTS.md) and use
[the V3 plan](COMPLETION_PLAN_V3.md) for implementation priorities.
Use a separate disposable database, synthetic profiles, and the local portal
for tests. Record the test environment and evidence in the audit.

The [README](README.md) documents locked installs, frontend checks, and the
controlled demo. For source changes, test empty, incomplete, malformed, and
rate-limited responses, as well as reductions in inventory. Each adapter
should state which operations it supports in the
[capability matrix](docs/SOURCE_SUPPORT.md).

Keep discovery, form preparation, and writes as separate capabilities.
Preserve application snapshots and receipt history when changing policy,
queue, or template behavior. Keep private test files outside version control.
