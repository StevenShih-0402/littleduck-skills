# Spec Delta

## MODIFIED Requirements

### Requirement: Service commands are confined to the configured scope

For each enabled service the gateway SHALL add the configured scope argument to every command it runs (`--repo <repo>` for `github` and `gitlab`, the configured repository for `woodpecker`, the configured zone for `cloudflare`, the configured bucket for `r2`, the configured server and job list for `jenkins`). A command that already carries a scope argument, or that uses a command name not belonging to the target service, MUST be refused. The only exception is `github` with `extra_repos`: a `--repo`/`-R` value equal to `repo` or to an entry of `extra_repos` SHALL be accepted and kept, and any other value MUST be refused.

#### Scenario: Agent targets another repository

- **WHEN** `ldops read github -- gh secret list --repo other/repo` is run
- **THEN** it is refused, stating that the repository comes from the config, and nothing is run

#### Scenario: Command for the wrong service

- **WHEN** `ldops read github -- woodpecker-cli repo secret ls` is run
- **THEN** it is refused because `woodpecker-cli` does not belong to `github`

#### Scenario: Extra repository selected

- **WHEN** `github` has `repo = "acme/code_city"` and `extra_repos = ["acme/code_city-releases"]`, and `ldops read github -- gh run list --repo acme/code_city-releases` is run
- **THEN** the gateway runs `gh run list --repo acme/code_city-releases` without adding the main repository

#### Scenario: Repository outside the list

- **WHEN** the same config is used and `ldops read github -- gh run list -R acme/other` is run
- **THEN** it is refused naming the configured repositories, and nothing is run

#### Scenario: Default stays the main repository

- **WHEN** `extra_repos` is set and `ldops read github -- gh run list` is run without `--repo`
- **THEN** the gateway adds `--repo acme/code_city`

### Requirement: API endpoints are confined to the configured repository

`gh api` and `glab api` SHALL be accepted only when the endpoint is a configured repository or a path under it: `repos/<repo>` for `github` (where `<repo>` is `repo` or an entry of `extra_repos`), `projects/<URL-encoded repo>` for `gitlab` (an optional leading `/` is ignored), or, for `github`, a configured container package as defined by the GHCR requirement. An endpoint outside them, `graphql`, an endpoint with a placeholder (`{owner}`, `{repo}`, `:fullpath`, `:id` and the like), or a `--hostname` option MUST be refused by `read` and `plan save`.

#### Scenario: Endpoint of another repository

- **WHEN** `github` is configured with `repo = "acme/myapp"` and `ldops read github -- gh api repos/other/repo` is run
- **THEN** it is refused and nothing is run

#### Scenario: Endpoint outside any repository

- **WHEN** a plan step for `github` has `command = ["gh", "api", "user"]` or `["gh", "api", "graphql", "-f", "query=…"]`
- **THEN** `plan save` rejects the plan, naming the step

#### Scenario: Placeholder endpoint

- **WHEN** `ldops read gitlab -- glab api projects/:fullpath/pipeline_schedules` is run
- **THEN** it is refused, because the gateway cannot verify the project

#### Scenario: Encoded GitLab project

- **WHEN** `gitlab` is configured with `repo = "acme/group/myapp"` and the endpoint is `projects/acme%2Fgroup%2Fmyapp/pipeline_schedules` (either case of `%2F`)
- **THEN** the endpoint is accepted as inside the configured repository

#### Scenario: Endpoint of an extra repository

- **WHEN** `github` has `extra_repos = ["acme/code_city-releases"]` and the gateway classifies `gh api repos/acme/code_city-releases/vulnerability-alerts`
- **THEN** it is accepted and classified L0 like the main repository

### Requirement: doctor checks prerequisites for enabled targets

`ldops doctor` SHALL check, for enabled roles and targets only: Python ≥ 3.11; that each needed CLI is on `PATH` (`ssh`; `hcloud` when a host has a `hetzner` section; `gh`, `glab`, `woodpecker-cli` or `rclone` for each enabled service that uses it; no CLI for `cloudflare` and `jenkins`, which use the gateway's built-in client); that each referenced environment variable name is set (without printing its value); that each SSH alias connects in batch mode; that the `[secrets]` directory exists outside the repository; and warn when Claude Code settings use `bypassPermissions` or lack a `permissions.ask` rule for `ldops approve`. When any role is enabled it SHALL also warn when neither `.claude/settings.json` nor `.claude/settings.local.json` registers `guard-secrets.sh` as a PreToolUse hook for `Bash` and for `Read`, or lacks the `permissions.deny` Read rules for `~/.ssh/**` and `~/.config/littleduck/secrets/**`; warn when the `[secrets]` directory is not under `~/.config/littleduck/secrets/` (so the default rules do not protect it); and, for each enabled host, warn when an identity file that `ssh -G <alias>` resolves to exists and can be read without a passphrase. These warnings MUST NOT print key material and MUST NOT make doctor exit non-zero. It SHALL print one line per check and exit non-zero if any required check fails.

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

#### Scenario: R2 without rclone

- **WHEN** `[services.r2] enabled = true` and `rclone` is not on `PATH`
- **THEN** doctor reports `rclone` as missing and exits non-zero

#### Scenario: Jenkins needs no Java

- **WHEN** `[services.jenkins] enabled = true`, Java is not installed and the variables named in `user_env` and `token_env` are set
- **THEN** doctor reports that jenkins uses the built-in client, passes both variable checks and makes no Java check

## ADDED Requirements

### Requirement: New service sections are validated

`ops/service-ops.toml` SHALL accept `[services.jenkins]` (`url` as https URL, non-empty `jobs`, required `user_env` and `token_env`), `[services.r2]` (`bucket`, `account_id`, required `access_key_env` and `secret_key_env`), and on `[services.github]` optional `extra_repos` (owner/name) and `packages` (owner/name). Credential fields MUST be environment variable names. Any invalid field MUST invalidate the whole config.

#### Scenario: Jenkins without a token variable

- **WHEN** `[services.jenkins] enabled = true` has `url` and `jobs` but no `token_env`
- **THEN** loading the config fails naming `services.jenkins.token_env`

#### Scenario: Token written as a value

- **WHEN** `[services.r2] secret_key_env = "abc123-secret-value"`
- **THEN** loading the config fails stating that only an environment variable name is allowed

#### Scenario: Host named like a new service

- **WHEN** `ops/host-ops.toml` defines `[hosts.jenkins]` or `[hosts.r2]`
- **THEN** loading the config fails because hosts cannot share a service name

#### Scenario: Plain http Jenkins

- **WHEN** `[services.jenkins] url = "http://ci.example.com"`
- **THEN** loading the config fails requiring an https URL

### Requirement: Jenkins is operated through the gateway's built-in client

For `jenkins` the gateway SHALL accept only `jk` commands and call the Jenkins REST API of the configured `url` with basic auth from `user_env`/`token_env`. A job argument MUST be one of the configured `jobs` (folder jobs written as `folder/name`); any other job MUST be refused. Credentials MUST NOT appear in argv, output or audit entries.

#### Scenario: Job outside the list

- **WHEN** `jobs = ["mygo-ci"]` and `ldops read jenkins -- jk build list other-job` is run
- **THEN** it is refused naming the configured jobs, and no request is made

#### Scenario: Token missing

- **WHEN** the variable named in `token_env` is unset and `ldops read jenkins -- jk job list` is run
- **THEN** it exits non-zero naming the variable, and no request is made

#### Scenario: Unsupported subcommand

- **WHEN** `ldops read jenkins -- jk credential list` is run
- **THEN** it is refused, listing the supported `jk` commands

### Requirement: Jenkins commands are tiered

`jk job list`, `jk build list <job>`, `jk build show <job> [<number>|last]` and `jk build log <job> <number>|last` SHALL be L0; the log output is masked and truncated like other logs. `jk build trigger <job> [--param KEY=VALUE…]` SHALL be L1. `jk build stop <job> <number>` SHALL be L2. `jk job delete` SHALL be forbidden. `[policy] extra_l2` applies.

#### Scenario: Read the latest console log

- **WHEN** `ldops read jenkins -- jk build log mygo-ci last` is run
- **THEN** the gateway prints the masked, truncated console text of the job's last build

#### Scenario: Trigger needs a plan

- **WHEN** `ldops read jenkins -- jk build trigger mygo-production` is run
- **THEN** it is refused as L1, pointing to a plan

#### Scenario: Trigger with parameters

- **WHEN** an approved plan step runs `jk build trigger mygo-production --param IMAGE_TAG=1.3.0`
- **THEN** the gateway posts the build with parameters and prints the queued item, without any credential in the output

### Requirement: R2 commands are confined to the configured bucket

For `r2` the gateway SHALL run `rclone` against a remote built only from the environment (S3 provider Cloudflare, endpoint from `account_id`, keys from the configured variables) and prefix each path argument with the configured bucket. A path with a remote (`:`), a `..` segment, a leading `/`, or the option `--config` or any `--s3-…` option MUST be refused.

#### Scenario: List backups

- **WHEN** `bucket = "site-backup"` and `ldops read r2 -- rclone lsl db/` is run
- **THEN** the gateway runs `rclone lsl <remote>:site-backup/db/` and prints the masked listing

#### Scenario: Other bucket by remote syntax

- **WHEN** `ldops read r2 -- rclone ls other:bucket` or `rclone ls ../other` is run
- **THEN** it is refused because the bucket comes from the config, and nothing is run

#### Scenario: Endpoint override

- **WHEN** `ldops read r2 -- rclone ls db/ --s3-endpoint https://evil.example` is run
- **THEN** it is refused, and nothing is run

#### Scenario: Keys never shown

- **WHEN** any r2 command runs
- **THEN** neither key value appears in argv, output or `audit.jsonl`

### Requirement: R2 commands are tiered

`rclone ls`, `lsl`, `lsf`, `lsjson` and `size` SHALL be L0. `rclone deletefile <path>` and `rclone delete <path>` with a non-empty path SHALL be L2. `rclone purge`, `rmdir`/`rmdirs` of the bucket root and `delete` without a path SHALL be forbidden. Any other `rclone` command, and an L0 command carrying an option outside its read-only option list, SHALL be L2.

#### Scenario: Unknown option on a listing

- **WHEN** the gateway classifies `rclone lsl db/ --drive-shared-with-me`
- **THEN** it is L2

#### Scenario: Size of a prefix

- **WHEN** the gateway classifies `rclone size db/`
- **THEN** it is L0

#### Scenario: Delete one object

- **WHEN** a plan step has `command = ["rclone", "deletefile", "db/2026-12-01.sql.gz"]`
- **THEN** it is L2

#### Scenario: Wipe the bucket

- **WHEN** a plan step has `command = ["rclone", "purge", "db"]` or `["rclone", "delete"]`
- **THEN** `plan save` rejects the plan as forbidden

### Requirement: GHCR container packages are reachable through gh api

When `[services.github] packages` lists `<owner>/<name>`, `gh api` SHALL accept `users/<owner>/packages/container/<name>` or `orgs/<owner>/…` and paths under it (`<name>` may contain `/` encoded as `%2F`). A GET of the package, `versions` or `versions/<id>` SHALL be L0; `-X DELETE` on `versions/<id>` SHALL be L2; DELETE of the package itself SHALL be forbidden. Unlisted packages MUST be refused.

#### Scenario: List image versions

- **WHEN** `packages = ["acme/myapp"]` and the gateway classifies `gh api users/acme/packages/container/myapp/versions --paginate`
- **THEN** it is L0

#### Scenario: Delete one version

- **WHEN** a plan step has `command = ["gh", "api", "-X", "DELETE", "orgs/acme/packages/container/myapp/versions/123"]`
- **THEN** it is L2

#### Scenario: Delete the whole package

- **WHEN** a plan step has `command = ["gh", "api", "-X", "DELETE", "users/acme/packages/container/myapp"]`
- **THEN** `plan save` rejects the plan as forbidden

#### Scenario: Unlisted package

- **WHEN** `ldops read github -- gh api users/acme/packages/container/other/versions` is run
- **THEN** it is refused naming the configured packages
