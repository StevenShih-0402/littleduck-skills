## MODIFIED Requirements

### Requirement: doctor checks prerequisites for enabled targets

`ldops doctor` SHALL check, for enabled roles and targets only: Python ≥ 3.11; that each needed CLI is on `PATH` (`ssh`; `hcloud` when a host has a `hetzner` section; `gh`, `glab` or `woodpecker-cli` for each enabled service that uses it); that each referenced environment variable name is set (without printing its value); that each SSH alias connects in batch mode; that the `[secrets]` directory exists outside the repository; and warn when Claude Code settings use `bypassPermissions` or lack a `permissions.ask` rule for `ldops approve`. When any role is enabled it SHALL also warn when neither `.claude/settings.json` nor `.claude/settings.local.json` registers `guard-secrets.sh` as a PreToolUse hook for `Bash` and for `Read`, or lacks the `permissions.deny` Read rules for `~/.ssh/**` and `~/.config/littleduck/secrets/**`; warn when the `[secrets]` directory is not under `~/.config/littleduck/secrets/` (so the default rules do not protect it); and, for each enabled host, warn when an identity file that `ssh -G <alias>` resolves to exists and can be read without a passphrase. These warnings MUST NOT print key material and MUST NOT make doctor exit non-zero. It SHALL print one line per check and exit non-zero if any required check fails.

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

#### Scenario: Secret guard not registered

- **WHEN** host-ops is enabled and the project settings have no `guard-secrets.sh` hook registration
- **THEN** doctor prints a warning that agents can read `~/.ssh/` and run `ssh` directly, pointing to re-running the installer
- **AND** its exit code is unaffected by this warning

#### Scenario: Secrets directory outside the protected location

- **WHEN** `[secrets] path` is `/srv/secrets/myapp`
- **THEN** doctor prints a warning that the directory is not covered by the default deny rules and must be added to `permissions.deny`

#### Scenario: Key without passphrase

- **WHEN** an enabled host's SSH alias resolves to an identity file that `ssh-keygen` can read with an empty passphrase
- **THEN** doctor prints a warning naming the file and recommending a passphrase plus ssh-agent, without printing any key content
