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
