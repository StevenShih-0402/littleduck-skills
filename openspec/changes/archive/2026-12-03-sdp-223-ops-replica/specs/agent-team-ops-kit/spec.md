# Spec Delta

## MODIFIED Requirements

### Requirement: Ops kit contents

The repository SHALL provide an `agent-team-ops/` kit directory outside this repo's `.claude/`, containing the agent definition templates `.claude/agents/gin.md` and `.claude/agents/replica.md`, the hook `.claude/hooks/guard-ops.sh`, the command `.claude/commands/ops.md`, the settings example `.claude/settings.json`, the example configs `ops/host-ops.example.toml` and `ops/service-ops.example.toml`, and the setup document `docs/ops-agents.md`. Its files MUST NOT contain company names, personal absolute paths, real hostnames, IP addresses or tokens.

#### Scenario: Kit files present

- **WHEN** the `agent-team-ops/` directory is listed
- **THEN** it contains `.claude/agents/gin.md`, `.claude/agents/replica.md`, `.claude/hooks/guard-ops.sh`, `.claude/commands/ops.md`, `.claude/settings.json`, `ops/host-ops.example.toml`, `ops/service-ops.example.toml` and `docs/ops-agents.md`

#### Scenario: Not active in this repo

- **WHEN** Claude Code is started at this repository's root
- **THEN** neither `gin` nor `replica` is listed as an available agent and `/ops` is not available

### Requirement: Setup document explains enablement and scope

`docs/ops-agents.md` SHALL explain: installing with `agent-team-ops`, the three states (not installed, installed but disabled, enabled) for each role, copying the example configs to `ops/host-ops.toml` and `ops/service-ops.toml`, `ldops doctor`, where audit, plan and approval records are stored, the approval flow through `/ops` (L1 in batch, L2 per step, expiry, single use), the secrets directory layout (`<主機>.env` for hosts, `services.env` for services), why `bypassPermissions` must not be used, how to merge new kit files into a project that installed a previous release, and the account-side measures (dedicated SSH key with passphrase, non-root deploy user, minimum-scope tokens per service).

#### Scenario: Reader enabling Gin

- **WHEN** a user follows `docs/ops-agents.md` on a project with the kit installed
- **THEN** they find the steps to create `ops/host-ops.toml`, set `enabled = true`, run `ldops doctor`, place the secrets file, and use `/ops`

#### Scenario: Upgrading from the read-only release

- **WHEN** a project installed the read-only release and re-runs the installer
- **THEN** the document tells the user that the existing `gin.md`, `guard-ops.sh` and `settings.json` are not overwritten and which lines to merge by hand

#### Scenario: Reader enabling Replica

- **WHEN** a user follows `docs/ops-agents.md` to let Replica set a GitHub Actions secret
- **THEN** they find the steps to create `ops/service-ops.toml`, enable `github` with its repository, log in with `gh auth login` or set the token variable, put the secret into `services.env`, run `ldops doctor` and `ldops secret check`, and use `/ops github …`

#### Scenario: Upgrading from the approval release

- **WHEN** a project installed the approval release (with `/ops` for hosts only) and re-runs the installer
- **THEN** the document tells the user that `replica.md` and `service-ops.example.toml` are added, that the existing `ops.md` is not overwritten, and how to merge the target dispatch into it

### Requirement: /ops command orchestrates plan, approval and execution

`.claude/commands/ops.md` SHALL make the main conversation resolve the target to a host (host-ops) or a service (service-ops), check that the role is enabled, obtain a plan from that role's agent in plan mode, save it with `ldops plan save`, ask the user with AskUserQuestion (all L1 steps together, each L2 step separately with its diff, verification and rollback), run `ldops approve` only for what the user approved, then dispatch the same agent in execution mode with the plan id and report. It MUST NOT approve anything the user did not choose.

#### Scenario: User declines an L2 step

- **WHEN** the user approves the L1 batch but declines L2 step `s3`
- **THEN** only `ldops approve <plan-id> --tier L1` is run, and the report states that `s3` was not executed

#### Scenario: Not enabled

- **WHEN** `ops/host-ops.toml` does not exist and `/ops production …` is used
- **THEN** the command reports that host-ops is not enabled with the enablement steps and dispatches no agent

#### Scenario: Service target dispatches Replica

- **WHEN** `/ops github 新增 DEPLOY_KEY` is used and `github` is an enabled service
- **THEN** the command dispatches the service-ops agent (template name Replica) in plan mode, not the host-ops agent

#### Scenario: Target is neither a host nor a service

- **WHEN** `/ops foo 重啟` is used and `foo` is neither an available host nor an available service
- **THEN** the command asks the user which target is meant and dispatches no agent

## ADDED Requirements

### Requirement: Replica agent definition limits tools and names its role

The `replica.md` template SHALL declare tools `Read, Grep, Glob, Bash` only (no `Write` or `Edit`), preload the `service-ops` skill, register `guard-ops.sh service-ops` as a PreToolUse hook for `Bash`, and carry the marker line `<!-- littleduck-role: service-ops -->` after its frontmatter.

#### Scenario: Definition read

- **WHEN** `agent-team-ops/.claude/agents/replica.md` is read
- **THEN** its tools are exactly `Read, Grep, Glob, Bash`, its skills include `service-ops`, its PreToolUse hook runs `guard-ops.sh service-ops` for `Bash`, and it contains `<!-- littleduck-role: service-ops -->`

### Requirement: Service example config is safe by default

`ops/service-ops.example.toml` SHALL set `enabled = false`, list the four services each with its own `enabled` switch and scope (repository or zone), name credentials only as environment variable names or CLI login state, and document `[secrets] source = "dir"` with `services.env` at a path outside the repository.

#### Scenario: Example read

- **WHEN** `ops/service-ops.example.toml` is parsed
- **THEN** it is valid TOML with top-level `enabled = false`, has `github`, `gitlab`, `cloudflare` and `woodpecker` under `services`, and no value contains a token, password, IP address or `user@host`

### Requirement: Ops hook covers the service-ops role

`guard-ops.sh service-ops` SHALL apply the same rules as for `host-ops` (only agent-side `ldops` subcommands, no chaining, plan id required for `plan show` and `run`) and SHALL decide enablement with `ldops status service-ops --check`.

#### Scenario: Replica checks secrets

- **WHEN** service-ops is enabled and the hook for `service-ops` receives `ldops secret check`
- **THEN** it exits 0

#### Scenario: Replica calls a service CLI directly

- **WHEN** the hook for `service-ops` receives `gh secret set DEPLOY_KEY`
- **THEN** it exits 2 and tells the agent that only `ldops` may be called
