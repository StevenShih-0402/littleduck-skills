# Spec Delta

## MODIFIED Requirements

### Requirement: Plan mode only observes

In plan mode the skill SHALL let the agent run only gateway L0 subcommands (`read`, `env check`, `status`, `doctor`, `audit`, `plan show`), and SHALL have it report the observed state (masked) and, for any needed change, a complete plan in the gateway's TOML plan format (each step with target, action, command or file fields, expected tier, `verify`, `rollback`, `why`, and `diff` for L2) that the main conversation can save with `ldops plan save` unchanged. The agent MUST NOT save or approve the plan itself.

#### Scenario: Change needed

- **WHEN** the env-name comparison shows `EXPORT_BUCKET` missing on production
- **THEN** the report lists the finding and a plan with an `env-push` step marked L2 carrying `diff` (names only), `verify` and `rollback`, and the agent does not attempt to modify the host

## ADDED Requirements

### Requirement: Execution mode only runs the approved plan

In execution mode the skill SHALL have the agent receive a plan id, run only `ldops plan show <plan-id>` and `ldops run <plan-id>` (optionally `--step`), never edit or re-create the plan, and report each step's result, verification, any rollback and any refusal. When the gateway refuses a step (not approved, expired, used, hash mismatch) the agent SHALL stop and report instead of retrying in another form.

#### Scenario: Step refused during execution

- **WHEN** `ldops run p-1` refuses step `s2` as not approved
- **THEN** the agent reports the refusal and the steps already executed, and makes no further gateway call to change the host

### Requirement: Deployment playbooks cover routine deploy, first deploy and config update

The skill SHALL provide three plan-producing playbooks: routine deployment, first deployment and configuration update. Each SHALL start with the L0 observations needed for the plan's `diff`, and each produced plan SHALL end its changing steps with the configured health check as `verify` and a rollback that never removes volumes.

#### Scenario: Routine deployment plan

- **WHEN** the agent is asked to deploy a new image of an existing service
- **THEN** its plan pulls, runs `docker compose up -d` with the health check as `verify`, and its rollback returns to the previously running image

#### Scenario: Configuration update plan

- **WHEN** the agent is asked to change a deployed configuration file
- **THEN** its plan uses a `put` or `env-push` step with `rollback = "restore"`, restarts only the affected services, and verifies with the health check

#### Scenario: First deployment plan

- **WHEN** the agent is asked to deploy a new service to production for the first time
- **THEN** its plan contains, in order, a `mkdir` step inside `app_dir`, a `put` step for the compose file, an `env-push` step, a `docker compose up -d` step whose `verify` is the configured health check, and every L2 step has `diff`, `verify` and `rollback`
