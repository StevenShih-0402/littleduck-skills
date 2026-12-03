# Spec Delta

## MODIFIED Requirements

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
