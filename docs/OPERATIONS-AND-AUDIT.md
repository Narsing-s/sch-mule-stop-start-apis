# Scheduler observability and audit

## Preflight validation

Before Anypoint authentication or lifecycle commands, the workflow validates
the schedule and master API inventory using Python's standard library.
Malformed times, unsupported regions, empty inventories, and control
characters in critical configuration are rejected before applications are touched.

## Execution audit

After the existing \`mule-execution-analytics.json\` is produced, the workflow
creates \`scheduler-audit.json\` with repository, run ID and URL, GitHub actor,
commit and ref, selected execution environment, action, Business Group,
execution counts, duration, and per-API result/state/duration.

Credentials, bearer tokens, and SMTP passwords are not written to the audit
record. The audit and analytics files are uploaded as a GitHub Actions artifact
with 90-day retention. Artifacts are per-run evidence, not a tamper-proof
long-term compliance archive; export them to an approved immutable logging
platform if policy requires it.

## Retry behavior

The controller retries state observation with bounded exponential backoff.
Lifecycle commands are not blindly replayed: a network error can happen after
Anypoint accepted a command, making a repeated START/STOP ambiguous.

## Quality gates

The Scheduler Quality Gates workflow compiles the Python modules, runs unit
tests for schedule parsing, next-action calculation, inventory validation and
audit generation, and validates the repository configuration.


## Runtime optimization estimate

The workflow calculates the scheduled stopped-hours window and multiplies it
by the current master inventory count to produce estimated API-hours avoided
per day. It does not infer monetary savings or claim that the estimate equals
actual billing reduction.

## Optional application health checks

Add public HTTPS health endpoints to `config/health-checks.txt` using
`api-name | https://host/health`. The workflow probes only configured
endpoints after a successful START state. Missing endpoint mappings are
reported as unconfigured rather than fabricated. Configured endpoint failures
are reported as degraded and fail the health-check step while preserving the
original lifecycle analytics and email notification path.
