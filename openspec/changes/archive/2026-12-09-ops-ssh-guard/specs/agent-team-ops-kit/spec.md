## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Settings example forces a native prompt for approval

The kit's `.claude/settings.json` SHALL list under `permissions.ask` every accepted form of invoking `ldops approve` (bare `ldops`, the relative path, and the `$CLAUDE_PROJECT_DIR`-anchored path) so Claude Code shows its own permission prompt on every approval, SHALL deny Write and Edit on the ops state directory, SHALL deny Read, Edit and Write on `~/.ssh/**` and `~/.config/littleduck/secrets/**`, SHALL register `"$CLAUDE_PROJECT_DIR"/.claude/skills/ops-gateway/hooks/guard-secrets.sh` under `hooks.PreToolUse` for `Bash` and for `Read|Grep|Glob|Edit|Write|NotebookEdit`, and MUST NOT set `defaultMode` to `bypassPermissions`. Because these rules live in the project settings, they apply to the main conversation and to every subagent, not only the ops agents.

#### Scenario: Example parsed

- **WHEN** `agent-team-ops/.claude/settings.json` is parsed as JSON
- **THEN** `permissions.ask` contains patterns matching `ldops approve` in all three invocation forms, `permissions.deny` covers Write and Edit of `~/.local/state/littleduck-ops/**` and Read, Edit and Write of `~/.ssh/**` and `~/.config/littleduck/secrets/**`, `hooks.PreToolUse` runs `guard-secrets.sh` for `Bash` and for the file tools, and no `defaultMode` is `bypassPermissions`

#### Scenario: Registered hook rejects a development agent's ssh

- **WHEN** a project is installed with `agent-team-ops` and the hook command registered for `Bash` in its `.claude/settings.json` is run with a `Bash` call `scp a prod:/tmp/`
- **THEN** it exits 2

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
