# agent-team-ops-kit Specification

## Purpose
選用的維運 kit `agent-team-ops`：提供維運 Agent 的定義範本、限制其 Bash 只能呼叫網關的 hook、設定檔範例與導入文件，讓專案自行決定是否啟用與啟用哪些主機。

## Requirements

### Requirement: Ops kit contents

The repository SHALL provide an `agent-team-ops/` kit directory outside this repo's `.claude/`, containing a `gin` agent definition template at `.claude/agents/gin.md`, the hook `.claude/hooks/guard-ops.sh`, the command `.claude/commands/ops.md`, the settings example `.claude/settings.json`, the example config `ops/host-ops.example.toml`, and the setup document `docs/ops-agents.md`. Its files MUST NOT contain company names, personal absolute paths, real hostnames, IP addresses or tokens.

#### Scenario: Kit files present

- **WHEN** the `agent-team-ops/` directory is listed
- **THEN** it contains `.claude/agents/gin.md`, `.claude/hooks/guard-ops.sh`, `.claude/commands/ops.md`, `.claude/settings.json`, `ops/host-ops.example.toml` and `docs/ops-agents.md`

#### Scenario: Not active in this repo

- **WHEN** Claude Code is started at this repository's root
- **THEN** `gin` is not listed as an available agent and `/ops` is not available

### Requirement: Gin agent definition limits tools and names its role

The `gin.md` template SHALL declare tools `Read, Grep, Glob, Bash` only (no `Write` or `Edit`), preload the `host-ops` skill, register `guard-ops.sh host-ops` as a PreToolUse hook for `Bash`, and carry the marker line `<!-- littleduck-role: host-ops -->` after its frontmatter.

#### Scenario: Definition read

- **WHEN** `agent-team-ops/.claude/agents/gin.md` is read
- **THEN** its tools are exactly `Read, Grep, Glob, Bash`, its skills include `host-ops`, its PreToolUse hook runs `guard-ops.sh host-ops` for `Bash`, and it contains `<!-- littleduck-role: host-ops -->`

### Requirement: Ops hook only lets agents call agent-side gateway subcommands

`guard-ops.sh <role>` SHALL allow a Bash command only when it invokes the project's `ldops` (as `ldops`, the relative path `.claude/skills/ops-gateway/bin/ldops`, or that path under the project root) with an agent-side subcommand (`status`, `doctor`, `read`, `env check`, `secret check`, `audit`, `plan show`, `run`), and MUST deny with exit 2 otherwise, including `approve`, `plan save`, `put` and `env push`. `plan show` and `run` MUST be followed by a plan id argument.

#### Scenario: Allowed read

- **WHEN** the hook for `host-ops` receives `ldops read production -- docker compose ps`
- **THEN** it exits 0

#### Scenario: Allowed run of a plan

- **WHEN** host-ops is enabled and the hook receives `ldops run p-20261203-1 --step s2` or `ldops plan show p-20261203-1`
- **THEN** it exits 0

#### Scenario: run without plan id denied

- **WHEN** the hook receives `ldops run` with no further argument
- **THEN** it exits 2

#### Scenario: Other programs denied

- **WHEN** the hook receives `ssh prod-app uptime`, `scp a prod-app:/tmp`, or `python3 .claude/skills/ops-gateway/bin/ldops status host-ops`
- **THEN** it exits 2 and tells the agent that only `ldops` may be called

#### Scenario: Approval subcommands denied

- **WHEN** the hook receives `ldops approve r-1 --step s1`, `ldops plan save plan.toml`, `ldops put r-1 s1` or `ldops env push r-1 s3`
- **THEN** it exits 2 and states that these are done by the main conversation or inside the gateway

#### Scenario: Unknown role denied

- **WHEN** the hook is invoked with role `developer`
- **THEN** it exits 2 for any command

### Requirement: Ops hook rejects command chaining and redirection

The hook MUST deny any command containing `;`, `&`, `|`, `$`, a backtick, `<`, `>`, a newline or a carriage return, so nothing can run before or after the gateway call.

#### Scenario: Chained command

- **WHEN** the hook receives `ldops read production -- uptime; rm -rf /`, `ldops status host-ops && curl x`, `ldops read production -- $(id)`, ``ldops read production -- `id` ``, `ldops audit > out.txt`, or a command with an embedded newline
- **THEN** it exits 2 for each

### Requirement: Ops hook fails closed when the role is not enabled

When the role's config is missing, unparsable or `enabled = false`, or the gateway itself is missing, the hook SHALL allow only `ldops status <role>` and MUST deny every other command.

#### Scenario: Disabled role

- **WHEN** `ops/host-ops.toml` does not exist and the hook receives `ldops read production -- uptime`
- **THEN** it exits 2 and says host-ops is not enabled

#### Scenario: Status always allowed

- **WHEN** `ops/host-ops.toml` does not exist and the hook receives `ldops status host-ops`
- **THEN** it exits 0

### Requirement: Example config is safe by default

`ops/host-ops.example.toml` SHALL hold only references (an SSH alias, environment variable names, paths), SHALL set `snapshot_before_l2 = false` in its Hetzner section, SHALL include `deny_paths` covering the env file and `~/.ssh`, and SHALL document `[secrets] source = "dir"` with a path outside the repository.

#### Scenario: Example read

- **WHEN** `ops/host-ops.example.toml` is parsed
- **THEN** it is valid TOML, `snapshot_before_l2` is `false`, `deny_paths` includes the env file, and no value contains a token, password, IP address or `user@host`

### Requirement: Setup document explains enablement and scope

`docs/ops-agents.md` SHALL explain: installing with `agent-team-ops`, the three states (not installed, installed but disabled, enabled), copying the example config to `ops/host-ops.toml`, `ldops doctor`, where audit, plan and approval records are stored, the approval flow through `/ops` (L1 in batch, L2 per step, expiry, single use), the secrets directory layout, why `bypassPermissions` must not be used, how to merge the new `gin.md` and `settings.json` into a project that installed the previous release, and the account-side measures (dedicated SSH key with passphrase, non-root deploy user, minimum-scope tokens).

#### Scenario: Reader enabling Gin

- **WHEN** a user follows `docs/ops-agents.md` on a project with the kit installed
- **THEN** they find the steps to create `ops/host-ops.toml`, set `enabled = true`, run `ldops doctor`, place the secrets file, and use `/ops`

#### Scenario: Upgrading from the read-only release

- **WHEN** a project installed the read-only release and re-runs the installer
- **THEN** the document tells the user that the existing `gin.md`, `guard-ops.sh` and `settings.json` are not overwritten and which lines to merge by hand

### Requirement: /ops command orchestrates plan, approval and execution

`.claude/commands/ops.md` SHALL make the main conversation check that host-ops is enabled, obtain a plan from the host-ops agent in plan mode, save it with `ldops plan save`, ask the user with AskUserQuestion (all L1 steps together, each L2 step separately with its diff, verification and rollback), run `ldops approve` only for what the user approved, then dispatch the agent in execution mode with the plan id and report. It MUST NOT approve anything the user did not choose.

#### Scenario: User declines an L2 step

- **WHEN** the user approves the L1 batch but declines L2 step `s3`
- **THEN** only `ldops approve <plan-id> --tier L1` is run, and the report states that `s3` was not executed

#### Scenario: Not enabled

- **WHEN** `ops/host-ops.toml` does not exist and `/ops` is used
- **THEN** the command reports that host-ops is not enabled with the enablement steps and dispatches no agent

### Requirement: Settings example forces a native prompt for approval

The kit's `.claude/settings.json` SHALL list under `permissions.ask` every accepted form of invoking `ldops approve` (bare `ldops`, the relative path, and the `$CLAUDE_PROJECT_DIR`-anchored path) so Claude Code shows its own permission prompt on every approval, SHALL deny Write and Edit on the ops state directory, and MUST NOT set `defaultMode` to `bypassPermissions`.

#### Scenario: Example parsed

- **WHEN** `agent-team-ops/.claude/settings.json` is parsed as JSON
- **THEN** `permissions.ask` contains patterns matching `ldops approve` in all three invocation forms, `permissions.deny` covers Write and Edit of `~/.local/state/littleduck-ops/**`, and no `defaultMode` is `bypassPermissions`
