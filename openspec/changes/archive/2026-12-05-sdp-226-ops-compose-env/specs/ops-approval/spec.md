# Spec Delta

## ADDED Requirements

### Requirement: Approval binds to the host's compose variables

The content hash of a host step SHALL include the target host's `compose_env` setting (variable names and file paths). Changing `compose_env` after approval MUST invalidate the approval of every step on that host.

#### Scenario: compose_env changed after approval

- **WHEN** step `s2` on host `api-staging` is approved and `ops/host-ops.toml` is then edited to point `LITTLEDUCK_API_IMAGE` to another file
- **THEN** `run` refuses `s2` because the content no longer matches the approval

## MODIFIED Requirements

### Requirement: plan show prints a stored plan

`ldops plan show <plan-id>` SHALL print every step with its id, target, action, tier, the command or file summary, verification, rollback and approval state (not approved, approved until a time, used, expired), with secrets masked. A rollback given as an action list SHALL be shown action by action, with `"restore"` shown as restoring the pre-upload backup. A step, verification or rollback running `docker compose` on a host with `compose_env` SHALL show which variables are supplied and from which files.

#### Scenario: Show after approval

- **WHEN** L1 steps of plan `p-1` are approved and `ldops plan show p-1` is run
- **THEN** each L1 step shows approved with its expiry time and each L2 step shows not approved

#### Scenario: Action-list rollback

- **WHEN** a `put` step has `rollback = ["restore", ["docker", "compose", "up", "-d"]]` and `ldops plan show` is run
- **THEN** it exits 0 and shows the rollback as restoring the backup followed by `docker compose up -d`

#### Scenario: Compose variables shown

- **WHEN** host `api-staging` sets `compose_env = { LITTLEDUCK_API_IMAGE = "image.txt" }` and a step runs `docker compose up -d api` there
- **THEN** `plan show` lists `LITTLEDUCK_API_IMAGE ← image.txt` for that step and shows no variable value
