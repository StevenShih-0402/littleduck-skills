# Spec Delta

## MODIFIED Requirements

### Requirement: Config files hold no secrets

The gateway SHALL read credentials only by reference: environment variable names (`token_env`), `~/.ssh/config` host aliases (`ssh`), and CLI login state. The gateway MUST reject a config where a host's `ssh` value contains `@`, a path, or an IP address literal, so connection details stay in the user's SSH config. A service's `token_env` MUST be an environment variable name, never a value.

#### Scenario: Raw SSH target rejected

- **WHEN** a host sets `ssh = "root@203.0.113.5"`
- **THEN** the gateway reports that `ssh` must be a `~/.ssh/config` alias and refuses to run commands for that host

#### Scenario: Service token given as a value

- **WHEN** `ops/service-ops.toml` sets `[services.cloudflare] token_env = "abc123-not-a-name"`
- **THEN** the config is rejected, naming `services.cloudflare.token_env`, and every service-ops subcommand except `status` and `doctor` exits non-zero

### Requirement: Commands are classified into tiers

Every command the gateway is asked to run SHALL be classified as L0 (read only), L1 (operation), L2 (change) or forbidden using built-in rules for host commands and for the `github`, `gitlab`, `cloudflare` and `woodpecker` services; a command that matches no rule MUST be classified L2. A project's `[policy] extra_l2` patterns SHALL only raise a command's tier and MUST NOT lower it.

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

#### Scenario: Service read-only commands

- **WHEN** the gateway classifies `gh secret list` for `github`, `woodpecker-cli repo secret ls` for `woodpecker` or `cf dns list` for `cloudflare`
- **THEN** each is L0

#### Scenario: Service changes

- **WHEN** the gateway classifies `gh secret set DEPLOY_KEY`, `woodpecker-cli repo secret add --name DEPLOY_KEY`, `cf dns create --type A --name test --content 192.0.2.1` or `cf dns delete <record-id>`
- **THEN** each is L2

#### Scenario: Service forbidden commands

- **WHEN** the gateway classifies `gh repo delete`, `glab repo delete`, `woodpecker-cli repo rm` or any Cloudflare zone deletion
- **THEN** each is forbidden

#### Scenario: Service unknown subcommand

- **WHEN** the gateway classifies `gh api repos/x/y -X DELETE` for `github`
- **THEN** it is L2

### Requirement: read runs only L0 commands on enabled targets

`ldops read <target> -- <argv…>` SHALL run the argv only when it is classified L0. A host target runs over SSH, non-interactively and with a connect timeout, in the host's `app_dir`, with arguments quoted so the remote shell receives exactly the given argv. A service target runs locally without a shell, with the service's scope argument added by the gateway. Any higher tier MUST be refused with its tier and the reason, without running it.

#### Scenario: L0 command runs

- **WHEN** host-ops is enabled and `ldops read production -- docker compose ps` is run
- **THEN** the gateway runs `docker compose ps` in `app_dir` on the host alias of `production` and prints the masked output

#### Scenario: Higher tier refused in phase 1

- **WHEN** `ldops read production -- docker compose restart api` is run
- **THEN** it exits non-zero, reports tier L1, and states that L1/L2 steps must be written into a plan and go through `plan save`, approval and `run`

#### Scenario: Shell metacharacters stay literal

- **WHEN** `ldops read production -- ls '/srv/myapp;reboot'` is run
- **THEN** the remote side receives a single path argument `/srv/myapp;reboot`, not two commands

#### Scenario: Service L0 command runs

- **WHEN** service-ops is enabled with `[services.github] enabled = true` and `repo = "acme/myapp"`, and `ldops read github -- gh secret list` is run
- **THEN** the gateway runs `gh secret list --repo acme/myapp` locally and prints the masked output

#### Scenario: Disabled service refused

- **WHEN** `[services.woodpecker] enabled = false` and `ldops read woodpecker -- woodpecker-cli repo secret ls` is run
- **THEN** it exits non-zero, records the refusal in the audit log and runs nothing

### Requirement: Every executed command is audited outside the repository

For every command it runs or refuses, the gateway SHALL append one JSON line to `audit.jsonl` in the state directory (`$LITTLEDUCK_OPS_STATE`, default `~/.local/state/littleduck-ops/<project>/`). Each line records time, project, role, target, argv, tier, decision, exit code, duration and the SHA-256 of the raw output; it MUST NOT contain raw output or masked secret values. `ldops audit` SHALL print the recorded entries: with `--role` only that role's entries; without it, the entries of every enabled role (refusing as before when no role is enabled).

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

#### Scenario: audit without --role follows the enabled roles

- **WHEN** only `service-ops` is enabled and `ldops audit` runs without `--role`
- **THEN** it prints the `service-ops` entries instead of refusing because `host-ops` is not enabled

### Requirement: doctor checks prerequisites for enabled targets

`ldops doctor` SHALL check, for enabled roles and targets only: Python ≥ 3.11; that each needed CLI is on `PATH` (`ssh`; `hcloud` when a host has a `hetzner` section; `gh`, `glab` or `woodpecker-cli` for each enabled service that uses it); that each referenced environment variable name is set (without printing its value); that each SSH alias connects in batch mode; that the `[secrets]` directory exists outside the repository; and warn when Claude Code settings use `bypassPermissions` or lack a `permissions.ask` rule for `ldops approve`. It SHALL print one line per check and exit non-zero if any required check fails.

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

#### Scenario: Service CLI missing

- **WHEN** `[services.gitlab] enabled = true` and `glab` is not on `PATH`
- **THEN** doctor reports `glab` as missing and exits non-zero
- **AND** no CLI check is made for a disabled service

## ADDED Requirements

### Requirement: Service commands are confined to the configured scope

For each enabled service the gateway SHALL add the configured scope argument to every command it runs (`--repo <repo>` for `github` and `gitlab`, the configured repository for `woodpecker`, the configured zone for `cloudflare`). A command that already carries a scope argument, or that uses a command name not belonging to the target service, MUST be refused.

#### Scenario: Agent targets another repository

- **WHEN** `ldops read github -- gh secret list --repo other/repo` is run
- **THEN** it is refused, stating that the repository comes from the config, and nothing is run

#### Scenario: Command for the wrong service

- **WHEN** `ldops read github -- woodpecker-cli repo secret ls` is run
- **THEN** it is refused because `woodpecker-cli` does not belong to `github`

### Requirement: Cloudflare is operated through the gateway's built-in client

For the `cloudflare` service the gateway SHALL accept `cf dns list`, `cf dns create`, and `cf dns delete` by record id or by `--name`/`--type` matching exactly one record, call the Cloudflare API for the configured zone with the token from `token_env`, and print masked text. A filtered `list` SHALL exit non-zero when nothing matches (or, with `--absent`, when something does). The token MUST NOT appear in argv, output or audit entries.

#### Scenario: List records

- **WHEN** `[services.cloudflare] zone = "example.com"` and `ldops read cloudflare -- cf dns list` is run
- **THEN** the gateway lists the zone's DNS records with id, type, name, content and proxied state

#### Scenario: Delete by match for rollback

- **WHEN** a record `test.example.com` of type `A` exists and `cf dns delete --name test --type A` runs
- **THEN** exactly that record is deleted; when two records match, nothing is deleted and the command exits non-zero

#### Scenario: Token missing

- **WHEN** the variable named in `token_env` is unset and `ldops read cloudflare -- cf dns list` is run
- **THEN** it exits non-zero naming the variable, and no request is made

### Requirement: secret check compares secret names only

`ldops secret check [<service>]` SHALL list the secret names in `<secrets.path>/services.env` and, for each enabled service that stores secrets (`github`, `gitlab`, `woodpecker`), the secret names present on that service, and report names missing on each service and names only on the service. Values MUST NOT be read from the services, printed or logged.

#### Scenario: Secret missing on one service

- **WHEN** `services.env` defines `DEPLOY_KEY=…` and GitHub has `DEPLOY_KEY` but Woodpecker does not
- **THEN** the report lists `DEPLOY_KEY` as missing on `woodpecker`
- **AND** the output and `audit.jsonl` contain no value from `services.env`

#### Scenario: secrets not configured

- **WHEN** `ops/service-ops.toml` has no `[secrets]` section and `ldops secret check` is run
- **THEN** it exits non-zero and states that `[secrets] source = "dir"` is required
