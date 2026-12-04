# host-ops-skill Specification

## Purpose
`host-ops` skill：正式環境主機操作 Agent（Gin）的流程步驟與 playbook，規定它只經網關觀察主機、以計畫回報需要的變更，不自行改動主機或程式碼。

## Requirements

### Requirement: Host-ops work starts with an enablement check

The `host-ops` skill SHALL make the agent run `ldops status host-ops` as its first step and, when host-ops is not enabled, report "未啟用" with the enablement instructions and stop without any other command.

#### Scenario: Not enabled

- **WHEN** the agent follows `host-ops` in a project without `ops/host-ops.toml`
- **THEN** its only gateway call is `ldops status host-ops` and its report states host-ops is not enabled and how to enable it

### Requirement: Plan mode only observes

In plan mode the skill SHALL let the agent run only gateway L0 subcommands (`read`, `env check`, `status`, `doctor`, `audit`, `plan show`), and SHALL have it report the observed state (masked) and, for any needed change, a complete plan in the gateway's TOML plan format (each step with target, action, command or file fields, expected tier, `verify`, `rollback`, `why`, and `diff` for L2) that the main conversation can save with `ldops plan save` unchanged. The agent MUST NOT save or approve the plan itself.

#### Scenario: Change needed

- **WHEN** the env-name comparison shows `EXPORT_BUCKET` missing on production
- **THEN** the report lists the finding and a plan with an `env-push` step marked L2 carrying `diff` (names only), `verify` and `rollback`, and the agent does not attempt to modify the host

### Requirement: L0 playbooks cover troubleshooting, env comparison and hardening

The skill SHALL provide three read-only playbooks: troubleshooting (compose status, bounded masked logs, disk, memory, health commands), env-name comparison (`ldops env check`), and a hardening checklist (key-only SSH, firewall, fail2ban, automatic security updates, non-root/read-only/cap-drop containers, docker log size limits) — each executed only through `ldops`.

#### Scenario: Troubleshooting request

- **WHEN** the agent is asked why the production API is down
- **THEN** it runs the troubleshooting playbook's L0 commands through `ldops read` and reports findings with the run commands listed

#### Scenario: Hardening check

- **WHEN** the agent runs the hardening playbook
- **THEN** each checklist item is reported as pass, fail or unknown with the L0 command that produced the evidence

### Requirement: Host-ops never edits code or bypasses the gateway

The skill SHALL state that the agent does not modify code, compose files, CI configuration or deployment scripts, does not call `ssh`, `scp` or any command other than `ldops`, does not read `deny_paths`, and does not attempt to recover masked values; changes to repository files are reported back for a developer agent to make in a PR.

#### Scenario: Compose file needs changing

- **WHEN** troubleshooting shows the compose file needs a new service setting
- **THEN** the agent reports the needed change for a developer agent and does not modify any file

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

### Requirement: Playbooks use gateway-supplied compose variables and container logs

The skill SHALL tell the agent that compose variables listed in the host's `compose_env` are supplied by the gateway, so the agent writes plain `docker compose …` commands and never prefixes them with `env NAME=…` or `-f`. The troubleshooting playbook SHALL read per-container logs with `docker logs --tail N <container>` for containers in the host's `containers` list, and fall back to `docker compose logs --tail N <service>` otherwise.

#### Scenario: Config update on a host with an image variable

- **WHEN** the agent plans a configuration update for a host whose compose file needs `LITTLEDUCK_API_IMAGE` and whose `compose_env` provides it
- **THEN** the plan's rebuild step is `["docker", "compose", "up", "-d", "<service>"]` at L1, without an `env` prefix or `-f`

#### Scenario: Logs for a listed container

- **WHEN** the agent troubleshoots host `api-staging` whose `containers` lists `littleduck-api-staging`
- **THEN** it reads logs with `ldops read api-staging -- docker logs --tail 200 littleduck-api-staging`
