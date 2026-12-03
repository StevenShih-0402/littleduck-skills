# ops-gateway Specification

## Purpose
維運網關 `ldops`：維運 Agent 碰外部系統的唯一通道，負責啟用判定、指令分級、唯讀執行、輸出遮罩與稽核紀錄，讓安全不依賴 Agent 自律。

## Requirements

### Requirement: Gateway is enabled only by a project config file

The gateway SHALL treat a role (`host-ops`, `service-ops`) as enabled only when `ops/<role>.toml` exists in the project root, parses as TOML and sets `enabled = true`. `ldops status <role>` SHALL report whether the role is enabled and list its enabled targets; every other subcommand MUST refuse with a non-zero exit when the role is not enabled.

#### Scenario: Config missing

- **WHEN** `ops/host-ops.toml` does not exist and `ldops status host-ops` is run
- **THEN** the output states host-ops is not enabled and how to enable it (copy the example file and set `enabled = true`)
- **AND** `ldops read production -- uptime` exits non-zero without contacting any host

#### Scenario: Config disabled

- **WHEN** `ops/host-ops.toml` sets `enabled = false`
- **THEN** `ldops status host-ops` reports not enabled and `ldops env check production` exits non-zero

#### Scenario: Enabled with per-target switches

- **WHEN** `ops/host-ops.toml` sets `enabled = true` with `[hosts.production] enabled = true` and `[hosts.staging] enabled = false`
- **THEN** `ldops status host-ops` lists `production` as available and `staging` as disabled
- **AND** `ldops read staging -- uptime` is refused

#### Scenario: Malformed config fails closed

- **WHEN** `ops/host-ops.toml` is not valid TOML, or an enabled host lacks `ssh` or `app_dir`
- **THEN** every subcommand except `status` and `doctor` exits non-zero and names the problem

### Requirement: Config files hold no secrets

The gateway SHALL read credentials only by reference: environment variable names (`token_env`), `~/.ssh/config` host aliases (`ssh`), and CLI login state. The gateway MUST reject a config where a host's `ssh` value contains `@`, a path, or an IP address literal, so connection details stay in the user's SSH config.

#### Scenario: Raw SSH target rejected

- **WHEN** a host sets `ssh = "root@203.0.113.5"`
- **THEN** the gateway reports that `ssh` must be a `~/.ssh/config` alias and refuses to run commands for that host

### Requirement: Commands are classified into tiers

Every command the gateway is asked to run SHALL be classified as L0 (read only), L1 (operation), L2 (change) or forbidden using built-in rules for host commands; a command that matches no rule MUST be classified L2. A project's `[policy] extra_l2` patterns SHALL only raise a command's tier and MUST NOT lower it.

#### Scenario: Read-only host command

- **WHEN** the gateway classifies `docker compose ps`, `docker compose logs --tail 200 --since 30m api`, `df -h` or `uptime`
- **THEN** each is L0

#### Scenario: Operation commands

- **WHEN** the gateway classifies `docker compose pull` or `docker compose restart api`
- **THEN** each is L1

#### Scenario: Unknown command defaults to L2

- **WHEN** the gateway classifies `some-unknown-tool --flag`
- **THEN** it is L2

#### Scenario: Forbidden commands

- **WHEN** the gateway classifies `docker compose down -v`, `mkfs.ext4 /dev/sda1`, `dd if=/dev/zero of=/dev/sda`, or `hcloud server delete myapp-prod`
- **THEN** each is forbidden

#### Scenario: Policy only tightens

- **WHEN** `[policy] extra_l2 = ["docker compose ps"]` is set
- **THEN** `docker compose ps` is classified L2
- **AND** no config value can make an L2 or forbidden command L0

#### Scenario: Unbounded log reads are not L0

- **WHEN** the gateway classifies `docker compose logs api` without `--tail`
- **THEN** it is not L0

### Requirement: File reads are limited to allowed paths

An `ls`, `cat` or `tail` on a host SHALL be L0 only when every path argument resolves inside one of the host's `read_paths` and inside none of its `deny_paths`; otherwise it MUST be refused by `read`.

#### Scenario: Denied path

- **WHEN** `deny_paths` contains `/srv/myapp/.env` and `ldops read production -- cat /srv/myapp/.env` is run
- **THEN** the command is refused and no SSH connection is made

#### Scenario: Traversal does not escape

- **WHEN** `read_paths` is `["/srv/myapp"]` and `ldops read production -- cat /srv/myapp/../../etc/passwd` is run
- **THEN** the command is refused

### Requirement: read runs only L0 commands on enabled targets

`ldops read <target> -- <argv…>` SHALL run the argv on the named enabled host over SSH, non-interactively and with a connect timeout, working in the host's `app_dir`, only when it is classified L0. Any higher tier MUST be refused with its tier and the reason, without running it. Arguments SHALL be quoted so the remote shell receives exactly the given argv.

#### Scenario: L0 command runs

- **WHEN** host-ops is enabled and `ldops read production -- docker compose ps` is run
- **THEN** the gateway runs `docker compose ps` in `app_dir` on the host alias of `production` and prints the masked output

#### Scenario: Higher tier refused in phase 1

- **WHEN** `ldops read production -- docker compose restart api` is run
- **THEN** it exits non-zero, reports tier L1, and states that L1/L2 steps must be written into a plan and go through `plan save`, approval and `run`

#### Scenario: Shell metacharacters stay literal

- **WHEN** `ldops read production -- ls '/srv/myapp;reboot'` is run
- **THEN** the remote side receives a single path argument `/srv/myapp;reboot`, not two commands

### Requirement: env check compares variable names only

`ldops env check <host>` SHALL compare the variable names in the repository file `env_template` with the variable names in the host's `env_file` and report names missing on the host and names only on the host. Variable values MUST NOT be transferred from the host, printed or logged.

#### Scenario: Missing variable found

- **WHEN** `env_template` lists `DATABASE_URL` and `EXPORT_BUCKET` and the host file defines only `DATABASE_URL`
- **THEN** the report lists `EXPORT_BUCKET` as missing on the host
- **AND** the output contains no value from either file

### Requirement: Output is masked before it reaches the agent

The gateway SHALL replace sensitive content in every output with `‹masked›`. Sensitive content: values of variables whose names contain `SECRET`, `TOKEN`, `PASS`, `KEY`, `DSN` or `DATABASE_URL`; `Authorization`/`Bearer` values; JWTs; private-key blocks; `ghp_`, `github_pat_`, `glpat-` tokens; `user:password@` in URLs; email addresses. Output over 200 lines SHALL keep only head and tail with an omission note.

#### Scenario: Secrets in log lines

- **WHEN** a command's output contains `DATABASE_URL=postgres://app:s3cret@db/app`, `Authorization: Bearer eyJhbGciOi.eyJzdWIi.sig` and `token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789`
- **THEN** the printed output contains none of `s3cret`, `eyJhbGciOi.eyJzdWIi.sig` or `ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789`, and contains `‹masked›`

#### Scenario: Private key block

- **WHEN** output contains a `-----BEGIN OPENSSH PRIVATE KEY-----` … `-----END OPENSSH PRIVATE KEY-----` block
- **THEN** the whole block body is replaced by `‹masked›`

#### Scenario: Long output truncated

- **WHEN** a command prints 1000 lines
- **THEN** the gateway prints the first and last lines with a note of how many lines were omitted, and no more than about 200 lines in total

### Requirement: Every executed command is audited outside the repository

For every command it runs or refuses, the gateway SHALL append one JSON line to `audit.jsonl` in the state directory (`$LITTLEDUCK_OPS_STATE`, default `~/.local/state/littleduck-ops/<project>/`). Each line records time, project, role, target, argv, tier, decision, exit code, duration and the SHA-256 of the raw output; it MUST NOT contain raw output or masked secret values. `ldops audit` SHALL print the recorded entries.

#### Scenario: Audit entry written

- **WHEN** `ldops read production -- docker compose ps` runs
- **THEN** `audit.jsonl` gains one line with `role` `host-ops`, `target` `production`, `tier` `L0`, the argv, the exit code and `out_sha256`

#### Scenario: Refusals are audited

- **WHEN** `ldops read production -- docker compose down -v` is refused as forbidden
- **THEN** `audit.jsonl` gains a line recording the refusal and no SSH connection is made

#### Scenario: No secret in audit

- **WHEN** a command's output contains `PASSWORD=hunter2`
- **THEN** no line in `audit.jsonl` contains `hunter2`

#### Scenario: State outside the repository

- **WHEN** `LITTLEDUCK_OPS_STATE` is unset
- **THEN** the audit file is written under `~/.local/state/littleduck-ops/<project>/`, not inside the project directory

### Requirement: doctor checks prerequisites for enabled targets

`ldops doctor` SHALL check, for enabled roles and targets only: Python ≥ 3.11, that each needed CLI is on `PATH` (`ssh`; `hcloud` only when a host has a `hetzner` section), that each referenced environment variable name is set (without printing its value), that each SSH alias connects in batch mode, that the `[secrets]` directory exists outside the repository, and warn when the project's Claude Code settings use `bypassPermissions` or lack a `permissions.ask` rule for `ldops approve`. It SHALL print one line per check and exit non-zero if any required check fails.

#### Scenario: Missing token variable

- **WHEN** a host's `hetzner.token_env` is `HCLOUD_TOKEN` and that variable is unset
- **THEN** doctor reports `HCLOUD_TOKEN` as not set and exits non-zero

#### Scenario: bypassPermissions warning

- **WHEN** `.claude/settings.json` sets `defaultMode` to `bypassPermissions`
- **THEN** doctor prints a warning that the approval prompt will not appear

#### Scenario: Missing approve ask rule

- **WHEN** neither `.claude/settings.json` nor `.claude/settings.local.json` lists an `ldops approve` pattern under `permissions.ask`
- **THEN** doctor prints a warning that approvals would not trigger Claude Code's native permission prompt

#### Scenario: Secrets directory inside the repository

- **WHEN** `[secrets] path` resolves inside the project directory
- **THEN** doctor reports the secrets check as failed and exits non-zero

### Requirement: Hetzner server description is a read-only target

When a host has a `[hosts.<name>.hetzner]` section, `ldops read <host> -- hcloud server describe` SHALL run locally against the configured `server` with the token taken from the environment variable named in `token_env`, as L0. Any other `hcloud` subcommand MUST NOT be L0.

#### Scenario: Describe configured server

- **WHEN** `hetzner.server = "myapp-prod"` and `ldops read production -- hcloud server describe` is run
- **THEN** the gateway runs `hcloud server describe myapp-prod` locally and prints the masked output
