# Production operations and approval controls

## Production is opt-in

The scheduler workflow accepts an \`execution_environment\` input and defaults
to \`sandbox\`, preserving the existing UI dispatch behavior. To execute
Production applications, select \`production\` in GitHub Actions **Run workflow**.
The job then targets the GitHub Environment named \`production\`, where GitHub
Environment protection rules can require approval before any job step runs.

The controller refuses to operate Production targets unless both conditions
are true:

1. The job is running in the GitHub Environment \`production\`.
2. \`PRODUCTION_APPROVAL_ENFORCED=true\` is configured as a variable in that
   GitHub Environment.

## One-time GitHub configuration

Repository administrators must configure **Settings → Environments → production**:

- Add required reviewers and enable prevention of self-review where available.
- Add \`ANYPOINT_CLIENT_ID\`, \`ANYPOINT_CLIENT_SECRET\`, and \`ANYPOINT_ORG_ID\`
  as environment secrets.
- Add variable \`PRODUCTION_APPROVAL_ENFORCED=true\` only after reviewer rules
  are configured and tested.
- Restrict deployment branches according to the release policy.

The repository integration cannot configure or verify Environment reviewer
settings through its available API permissions.

## Operational notes

- Production operations must be started from GitHub Actions with
  \`execution_environment=production\`. The existing UI remains unchanged and
  defaults to Sandbox.
- Automatic scheduled runs continue to use Sandbox. Do not put Production
  targets in the automatically scheduled inventory until an approved
  production scheduling design is configured.
- A GitHub Environment approval does not replace the organization's external
  change-management approval; record the change ticket in the run description.
- The controller verifies final lifecycle state. It does not claim to drain
  queues or guarantee all in-flight messages completed.

## Rollback

All upgrade changes are isolated to the upgrade branch. Close the pull request
or revert its merge commit to roll back the additive controls.
