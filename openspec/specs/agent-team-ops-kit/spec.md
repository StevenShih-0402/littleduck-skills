# agent-team-ops-kit Specification

## Purpose
選用的維運 kit `agent-team-ops`：提供維運 Agent 的定義範本、限制其 Bash 只能呼叫網關的 hook、設定檔範例與導入文件，讓專案自行決定是否啟用與啟用哪些主機。

## Requirements

### Requirement: Ops kit contents

The repository SHALL provide an `agent-team-ops/` kit directory outside this repo's `.claude/`, containing the agent definition templates `.claude/agents/gin.md` and `.claude/agents/replica.md`, the hook `.claude/hooks/guard-ops.sh`, the command `.claude/commands/ops.md`, the settings example `.claude/settings.json`, the example configs `ops/host-ops.example.toml` and `ops/service-ops.example.toml`, and the setup document `docs/ops-agents.md`. Its files MUST NOT contain company names, personal absolute paths, real hostnames, IP addresses or tokens.

#### Scenario: Kit files present

- **WHEN** the `agent-team-ops/` directory is listed
- **THEN** it contains `.claude/agents/gin.md`, `.claude/agents/replica.md`, `.claude/hooks/guard-ops.sh`, `.claude/commands/ops.md`, `.claude/settings.json`, `ops/host-ops.example.toml`, `ops/service-ops.example.toml` and `docs/ops-agents.md`

#### Scenario: Not active in this repo

- **WHEN** Claude Code is started at this repository's root
- **THEN** neither `gin` nor `replica` is listed as an available agent and `/ops` is not available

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

`docs/ops-agents.md` SHALL explain: installing with `agent-team-ops`, the three states (not installed, installed but disabled, enabled) for each role, copying the example configs to `ops/host-ops.toml` and `ops/service-ops.toml`, `ldops doctor`, where audit, plan and approval records are stored, the approval flow through `/ops` (L1 in batch, L2 per step, expiry, single use), the secrets directory layout (`<主機>.env` for hosts, `services.env` for services), why `bypassPermissions` must not be used, how to merge new kit files into a project that installed a previous release, the account-side measures (dedicated SSH key with passphrase, non-root deploy user, minimum-scope tokens per service), and the secret guard: which paths and commands it blocks for every agent, that it is a hook-level guard which a determined command can still bypass, and that the key must carry a passphrase and be loaded only into ssh-agent so the key file itself is useless to anyone who reads it.

#### Scenario: Reader enabling Gin

- **WHEN** a user follows `docs/ops-agents.md` on a project with the kit installed
- **THEN** they find the steps to create `ops/host-ops.toml`, set `enabled = true`, run `ldops doctor`, place the secrets file, and use `/ops`

#### Scenario: Upgrading from the read-only release

- **WHEN** a project installed the read-only release and re-runs the installer
- **THEN** the document tells the user that the existing `gin.md` and `guard-ops.sh` are not overwritten and which lines to merge by hand, and that `settings.json` is merged automatically

#### Scenario: Reader enabling Replica

- **WHEN** a user follows `docs/ops-agents.md` to let Replica set a GitHub Actions secret
- **THEN** they find the steps to create `ops/service-ops.toml`, enable `github` with its repository, log in with `gh auth login` or set the token variable, put the secret into `services.env`, run `ldops doctor` and `ldops secret check`, and use `/ops github …`

#### Scenario: Upgrading from the approval release

- **WHEN** a project installed the approval release (with `/ops` for hosts only) and re-runs the installer
- **THEN** the document tells the user that `replica.md` and `service-ops.example.toml` are added, that the existing `ops.md` is not overwritten, and how to merge the target dispatch into it

#### Scenario: Reader checking the secret guard's limits

- **WHEN** a user reads the account-side section of `docs/ops-agents.md`
- **THEN** they find that the secret guard blocks direct `ssh`/`scp`/`sftp`/`rsync` and reads of `~/.ssh/` and the secrets directory for every agent, that it can be bypassed by an obfuscated command, and that a passphrase-protected key loaded into ssh-agent is the measure that keeps the key itself out of reach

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

### Requirement: Settings example forces a native prompt for approval

The kit's `.claude/settings.json` SHALL list under `permissions.ask` every accepted form of invoking `ldops approve` (bare `ldops`, the relative path, and the `$CLAUDE_PROJECT_DIR`-anchored path) so Claude Code shows its own permission prompt on every approval, SHALL deny Write and Edit on the ops state directory, SHALL deny Read, Edit and Write on `~/.ssh/**` and `~/.config/littleduck/secrets/**`, SHALL register `"$CLAUDE_PROJECT_DIR"/.claude/skills/ops-gateway/hooks/guard-secrets.sh` under `hooks.PreToolUse` for `Bash` and for `Read|Grep|Glob|Edit|Write|NotebookEdit`, and MUST NOT set `defaultMode` to `bypassPermissions`. Because these rules live in the project settings, they apply to the main conversation and to every subagent, not only the ops agents.

#### Scenario: Example parsed

- **WHEN** `agent-team-ops/.claude/settings.json` is parsed as JSON
- **THEN** `permissions.ask` contains patterns matching `ldops approve` in all three invocation forms, `permissions.deny` covers Write and Edit of `~/.local/state/littleduck-ops/**` and Read, Edit and Write of `~/.ssh/**` and `~/.config/littleduck/secrets/**`, `hooks.PreToolUse` runs `guard-secrets.sh` for `Bash` and for the file tools, and no `defaultMode` is `bypassPermissions`

#### Scenario: Registered hook rejects a development agent's ssh

- **WHEN** a project is installed with `agent-team-ops` and the hook command registered for `Bash` in its `.claude/settings.json` is run with a `Bash` call `scp a prod:/tmp/`
- **THEN** it exits 2

### Requirement: Replica agent definition limits tools and names its role

The `replica.md` template SHALL declare tools `Read, Grep, Glob, Bash` only (no `Write` or `Edit`), preload the `service-ops` skill, register `guard-ops.sh service-ops` as a PreToolUse hook for `Bash`, and carry the marker line `<!-- littleduck-role: service-ops -->` after its frontmatter.

#### Scenario: Definition read

- **WHEN** `agent-team-ops/.claude/agents/replica.md` is read
- **THEN** its tools are exactly `Read, Grep, Glob, Bash`, its skills include `service-ops`, its PreToolUse hook runs `guard-ops.sh service-ops` for `Bash`, and it contains `<!-- littleduck-role: service-ops -->`

### Requirement: Service example config is safe by default

`ops/service-ops.example.toml` SHALL set `enabled = false`, list the six services (`github`, `gitlab`, `cloudflare`, `woodpecker`, `jenkins`, `r2`) each with its own `enabled` switch and scope (repository or zone), name credentials only as environment variable names or CLI login state, and document `[secrets] source = "dir"` with `services.env` at a path outside the repository.

#### Scenario: Example read

- **WHEN** `ops/service-ops.example.toml` is parsed
- **THEN** it is valid TOML with top-level `enabled = false`, has `github`, `gitlab`, `cloudflare`, `woodpecker`, `jenkins` and `r2` under `services`, each new service with `enabled = false`, and no value contains a token, password, IP address or `user@host`

### Requirement: Ops hook covers the service-ops role

`guard-ops.sh service-ops` SHALL apply the same rules as for `host-ops` (only agent-side `ldops` subcommands, no chaining, plan id required for `plan show` and `run`) and SHALL decide enablement with `ldops status service-ops --check`.

#### Scenario: Replica checks secrets

- **WHEN** service-ops is enabled and the hook for `service-ops` receives `ldops secret check`
- **THEN** it exits 0

#### Scenario: Replica calls a service CLI directly

- **WHEN** the hook for `service-ops` receives `gh secret set DEPLOY_KEY`
- **THEN** it exits 2 and tells the agent that only `ldops` may be called

### Requirement: Setup document explains the /ship-issue integration

`docs/ops-agents.md` SHALL explain how the ops agents join `/ship-issue`: the `[OPS:pre|post][role]` tasks the architect writes, when steps 5.5 and 10.5 run, that the user is asked only to approve ops steps, what happens when a role is disabled or the kit is not installed, and that an existing project must merge the new `ship-issue.md` and `handoff-template.md` by hand because the installer does not overwrite them.

#### Scenario: Reader using ops with /ship-issue

- **WHEN** a user with both the agent-team kit and the ops kit reads `docs/ops-agents.md`
- **THEN** they find which issue needs `[OPS:pre]` versus `[OPS:post]` tasks, where they will be asked to approve, and that a disabled role turns `[OPS:pre]` into a manual stop

#### Scenario: Upgrading an existing agent-team project

- **WHEN** a project installed an agent-team kit before this release and re-runs the installer
- **THEN** the document tells the user that `issue-architect` and `issue-integrator` are updated, and that `ship-issue.md`, `handoff-template.md` and `CLAUDE.md` are not overwritten and must be merged from the kit by hand

### Requirement: Secret guard hook protects key and secrets paths from file tools

The `ops-gateway` skill SHALL ship a hook `hooks/guard-secrets.sh` that, as a PreToolUse hook for `Read`, `Grep`, `Glob`, `Edit`, `Write` and `NotebookEdit`, denies with exit 2 when the target path (with `~` expanded and symlinks resolved) is inside `~/.ssh/` or `~/.config/littleduck/secrets/` or is a file named `services.env`. For `Grep` and `Glob` it MUST also deny a search root that contains one of those directories. Other paths MUST be allowed with exit 0.

#### Scenario: Read of the ops key denied

- **WHEN** the hook receives a `Read` call with `file_path` `~/.ssh/ops_ed25519`
- **THEN** it exits 2 and stderr says the path is protected

#### Scenario: Symlink into the key directory denied

- **WHEN** the project contains a symlink `link` pointing to `~/.ssh/` and the hook receives `Read` of `link/ops_ed25519`
- **THEN** it exits 2

#### Scenario: Grep rooted at the home directory denied

- **WHEN** the hook receives a `Grep` call whose `path` is the home directory
- **THEN** it exits 2

#### Scenario: services.env denied by name

- **WHEN** the hook receives a `Read` call for `/tmp/x/services.env`
- **THEN** it exits 2

#### Scenario: Ordinary project file allowed

- **WHEN** the hook receives a `Read` call for a file inside the project
- **THEN** it exits 0

### Requirement: Secret guard hook blocks direct remote-shell commands for every agent

`guard-secrets.sh`, as a PreToolUse hook for `Bash`, SHALL deny with exit 2 a command that runs `ssh`, `scp`, `sftp`, `rsync` or `ssh-add` in command position of any segment (also behind wrappers such as `env`, `sudo`, `xargs` or `bash -c`), or whose text references the home `.ssh` directory, `.config/littleduck/secrets` or `services.env`. Segments starting with the project's `ldops` MUST NOT be checked; other commands MUST be allowed.

#### Scenario: Development agent runs ssh

- **WHEN** the hook receives a `Bash` command `ssh prod-app uptime`
- **THEN** it exits 2 and stderr tells the agent to use `ldops`

#### Scenario: scp behind a wrapper

- **WHEN** the hook receives `env FOO=1 /usr/bin/scp a prod:/tmp/`
- **THEN** it exits 2

#### Scenario: ssh inside bash -c

- **WHEN** the hook receives `bash -c "rsync -a . prod:/srv"`
- **THEN** it exits 2

#### Scenario: Reading the key through Bash

- **WHEN** the hook receives `cat ~/.ssh/ops_ed25519`
- **THEN** it exits 2

#### Scenario: Gateway allowed

- **WHEN** the hook receives `.claude/skills/ops-gateway/bin/ldops read prod-app docker compose ps`
- **THEN** it exits 0

#### Scenario: ssh mentioned as an argument allowed

- **WHEN** the hook receives `git log --grep ssh`
- **THEN** it exits 0

#### Scenario: Chained after ldops still checked

- **WHEN** the hook receives `ldops status host-ops; ssh prod-app`
- **THEN** it exits 2

### Requirement: Setup document explains the extended services

`docs/ops-agents.md` SHALL explain, for `jenkins`, `r2` and the GitHub `packages`/`extra_repos` fields: what each enables, that Jenkins uses the built-in client with a dedicated user's API token (no Java), that R2 needs `rclone` and a bucket-scoped R2 API token, and that the GitHub token needs `read:packages` (and `delete:packages` only when version deletion is planned).

#### Scenario: Reader enabling R2 backup checks

- **WHEN** a user follows `docs/ops-agents.md` to let Replica confirm DB backups in R2
- **THEN** they find the steps to install `rclone`, create an R2 API token limited to one bucket, set `bucket`, `account_id` and the two key variable names in `[services.r2]`, and run `ldops doctor`

#### Scenario: Reader enabling Jenkins

- **WHEN** a user follows the document to enable `jenkins`
- **THEN** they find that `url` must be https, `jobs` limits what the agent can see and trigger, and that no Java installation is needed

### Requirement: Host example config denies the .git directory

The `deny_paths` in `ops/host-ops.example.toml` SHALL include the `.git` directory of the application directory, and `docs/ops-agents.md` SHALL tell users of an existing project to add it to their own config.

#### Scenario: Example read

- **WHEN** the example config is enabled and `ldops read production -- cat /srv/myapp/.git/config` is run
- **THEN** it is refused
