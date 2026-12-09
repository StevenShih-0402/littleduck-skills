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

- **WHEN** the gateway classifies `gh repo edit --visibility public` for `github`
- **THEN** it is L2

#### Scenario: Service API write stays L2

- **WHEN** `github` is configured with `repo = "acme/myapp"` and the gateway classifies `gh api repos/acme/myapp -X DELETE`
- **THEN** it is L2

### Requirement: File reads are limited to allowed paths

An `ls`, `cat` or `tail` on a host SHALL be L0 only when every path argument resolves inside one of the host's `read_paths` and inside none of its `deny_paths`; otherwise it MUST be refused by `read`.

#### Scenario: Denied path

- **WHEN** `deny_paths` contains `/srv/myapp/.env` and `ldops read production -- cat /srv/myapp/.env` is run
- **THEN** the command is refused and no SSH connection is made

#### Scenario: Traversal does not escape

- **WHEN** `read_paths` is `["/srv/myapp"]` and `ldops read production -- cat /srv/myapp/../../etc/passwd` is run
- **THEN** the command is refused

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

### Requirement: env check compares variable names only

`ldops env check <host>` SHALL compare the variable names in the repository file `env_template` with the variable names in the host's `env_file` and report names missing on the host and names only on the host. Variable values MUST NOT be transferred from the host, printed or logged.

#### Scenario: Missing variable found

- **WHEN** `env_template` lists `DATABASE_URL` and `EXPORT_BUCKET` and the host file defines only `DATABASE_URL`
- **THEN** the report lists `EXPORT_BUCKET` as missing on the host
- **AND** the output contains no value from either file

### Requirement: Output is masked before it reaches the agent

The gateway SHALL replace sensitive content in every output with `‹masked›`. Sensitive content: values of variables whose names contain `SECRET`, `TOKEN`, `PASS`, `KEY`, `DSN` or `DATABASE_URL`, or are listed in the role config's `[policy] extra_mask_names`; `Authorization`/`Bearer` values; JWTs; private-key blocks; `ghp_`, `github_pat_`, `glpat-` tokens; `user:password@` in URLs; email addresses. In command output only (not in plan contents, `plan show` or audit argv), the last octet of IPv4 addresses and all but the first three groups of IPv6 addresses SHALL also be masked. `extra_mask_names` SHALL only add masking. Output over 200 lines SHALL keep only head and tail with an omission note.

#### Scenario: Secrets in log lines

- **WHEN** a command's output contains `DATABASE_URL=postgres://app:s3cret@db/app`, `Authorization: Bearer eyJhbGciOi.eyJzdWIi.sig` and `token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789`
- **THEN** the printed output contains none of `s3cret`, `eyJhbGciOi.eyJzdWIi.sig` or `ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789`, and contains `‹masked›`

#### Scenario: Private key block

- **WHEN** output contains a `-----BEGIN OPENSSH PRIVATE KEY-----` … `-----END OPENSSH PRIVATE KEY-----` block
- **THEN** the whole block body is replaced by `‹masked›`

#### Scenario: Long output truncated

- **WHEN** a command prints 1000 lines
- **THEN** the gateway prints the first and last lines with a note of how many lines were omitted, and no more than about 200 lines in total

#### Scenario: Extra mask names

- **WHEN** `[policy] extra_mask_names = ["ECPAY_HASH_IV", "ECPAY_MERCHANT_ID"]` and output contains `ECPAY_HASH_IV=abc123` and `"ECPAY_MERCHANT_ID": "3002607"`
- **THEN** neither `abc123` nor `3002607` is printed, the names stay visible, and the same masking applies to audit entries

#### Scenario: Invalid extra mask name

- **WHEN** `[policy] extra_mask_names` contains a value that is not an environment variable name, such as `"a b"`
- **THEN** the config is rejected, naming `policy.extra_mask_names`

#### Scenario: IP addresses in logs

- **WHEN** output contains `client=203.0.113.45` and `from 2001:db8:85a3:8d3:1319:8a2e:370:7348`
- **THEN** the printed output shows `203.0.113.‹masked›` and `2001:db8:85a3:‹masked›`

#### Scenario: IP kept where the user approves it

- **WHEN** a service-ops plan step runs `cf dns create --type A --name api --content 203.0.113.5` and `ldops plan show` is run
- **THEN** the output shows `203.0.113.5` in full, and the audit entry for the step records it in full

#### Scenario: Non-IP text is kept

- **WHEN** output contains the time `12:34:56`, the version `0.1.0-9f18489` and `1.2.3`
- **THEN** none of them is masked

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

### Requirement: Hetzner server description is a read-only target

When a host has a `[hosts.<name>.hetzner]` section, `ldops read <host> -- hcloud server describe` SHALL run locally against the configured `server` with the token taken from the environment variable named in `token_env`, as L0. Any other `hcloud` subcommand MUST NOT be L0.

#### Scenario: Describe configured server

- **WHEN** `hetzner.server = "myapp-prod"` and `ldops read production -- hcloud server describe` is run
- **THEN** the gateway runs `hcloud server describe myapp-prod` locally and prints the masked output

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

### Requirement: Compose commands receive host-file variables

A host MAY set `compose_env`, mapping environment variable names to files inside `app_dir`. Whenever the gateway runs a `docker compose` command on that host — via `read`, or as a plan step's command, `verify` or rollback — it SHALL read each file's content on the host and pass it as that variable to the compose process, without changing the command's tier. The values MUST NOT be sent to the agent or written to plans or the audit log.

#### Scenario: L0 compose read with an image variable

- **WHEN** host `api-staging` sets `compose_env = { LITTLEDUCK_API_IMAGE = "image.txt" }` and `ldops read api-staging -- docker compose logs --tail 50 api` is run
- **THEN** the gateway runs the compose command on the host with `LITTLEDUCK_API_IMAGE` set from `app_dir/image.txt` and the configured `-f` compose file, and prints the masked output
- **AND** the audit entry records the command and the variable name, not its value

#### Scenario: Rebuild stays L1

- **WHEN** a plan step on that host has `command = ["docker", "compose", "up", "-d", "api"]`
- **THEN** the step is classified L1 and is executed with `LITTLEDUCK_API_IMAGE` set from `image.txt` and `-f` set to the configured compose file

#### Scenario: Variable file missing on the host

- **WHEN** `image.txt` does not exist in `app_dir` and a compose command is run on that host
- **THEN** the compose command is not started and the gateway reports a non-zero exit naming the missing file

#### Scenario: Non-compose commands are unaffected

- **WHEN** `ldops read api-staging -- df -h` is run on a host with `compose_env`
- **THEN** the command runs without the `compose_env` variables

#### Scenario: Agent-supplied env prefix is not special

- **WHEN** the gateway classifies `env LITTLEDUCK_API_IMAGE=x docker compose up -d api`
- **THEN** it is L2 and no compose file or `compose_env` is added to it

### Requirement: compose_env entries are validated

The gateway SHALL reject a host config whose `compose_env` is not a table of strings, whose names are not environment variable names (`[A-Z_][A-Z0-9_]*`), whose names look like secrets (contain `SECRET`, `TOKEN`, `PASS`, `KEY`, `DSN`, `DATABASE_URL` or `CREDENTIAL`), or whose files resolve outside `app_dir` or inside `deny_paths`.

#### Scenario: Secret-looking name rejected

- **WHEN** a host sets `compose_env = { DB_PASSWORD = "pw.txt" }`
- **THEN** the config is rejected, naming `hosts.<name>.compose_env.DB_PASSWORD`, and every host-ops subcommand except `status` and `doctor` exits non-zero

#### Scenario: File outside app_dir rejected

- **WHEN** a host with `app_dir = "/opt/app"` sets `compose_env = { APP_IMAGE = "../other/image.txt" }`
- **THEN** the config is rejected, naming the entry and stating the file must be inside `app_dir`

#### Scenario: Denied file rejected

- **WHEN** `deny_paths` contains `/opt/app/.env` and `compose_env = { APP_IMAGE = ".env" }`
- **THEN** the config is rejected

### Requirement: Container commands are limited to the host's container list

A host MAY set `containers`, a list of container names belonging to it. `docker logs` with a numeric `--tail`/`-n`, without `-f`/`--follow`, naming a single listed container SHALL be L0; any other `docker logs` MUST NOT be L0. When `containers` is set, `docker inspect` SHALL be L0 only if, besides the existing `--format` rule, every named container is listed. When `containers` is not set, `docker logs` SHALL be L2 and `docker inspect` SHALL keep its existing rule.

#### Scenario: Listed container logs

- **WHEN** `containers = ["littleduck-api-staging"]` and the gateway classifies `docker logs --tail 100 littleduck-api-staging`
- **THEN** it is L0

#### Scenario: Unlisted container logs

- **WHEN** `containers = ["littleduck-api-staging"]` and the gateway classifies `docker logs --tail 100 mygo-api`
- **THEN** it is L2 with a reason naming the container list

#### Scenario: Unbounded or following logs

- **WHEN** the gateway classifies `docker logs littleduck-api-staging` or `docker logs -f --tail 10 littleduck-api-staging`
- **THEN** neither is L0

#### Scenario: Inspect outside the list

- **WHEN** `containers = ["littleduck-api-staging"]` and the gateway classifies `docker inspect --format {{.State.Status}} mygo-api`
- **THEN** it is L2

#### Scenario: No container list keeps current behavior

- **WHEN** a host has no `containers` setting
- **THEN** `docker inspect --format {{.State.Status}} any-container` is L0 and `docker logs --tail 10 any-container` is L2

### Requirement: CI logs, schedules and pull requests are readable at L0

For `gitlab`, `glab schedule list` and `glab ci trace` with exactly one job id or job name SHALL be L0. For `github`, `gh pr list` and `gh pr view` with at most one PR number or branch SHALL be L0. `glab ci trace` without a job MUST NOT be L0. Their output SHALL be masked and truncated like any other command output, and a trace that is still streaming SHALL stop at the command timeout.

#### Scenario: Job log read

- **WHEN** gitlab service-ops is enabled and `ldops read gitlab -- glab ci trace 224356863` is run
- **THEN** the gateway runs `glab ci trace --repo <configured repo> 224356863` and prints the masked output

#### Scenario: Secrets in a job log are masked

- **WHEN** a job log contains `DEPLOY_TOKEN=glpat-ABCDEFGHIJ0123456789`
- **THEN** the printed output does not contain `glpat-ABCDEFGHIJ0123456789`

#### Scenario: Trace without a job is not L0

- **WHEN** the gateway classifies `glab ci trace` with no job argument
- **THEN** it is not L0, because glab would open an interactive picker

#### Scenario: Schedules and pull requests

- **WHEN** the gateway classifies `glab schedule list`, `gh pr list --state open` or `gh pr view 42`
- **THEN** each is L0

#### Scenario: Workflow run log

- **WHEN** the gateway classifies `gh run view 123 --log`
- **THEN** it is L0

### Requirement: Pull request URLs are refused

`gh pr view` and `gh pr list` MUST NOT take a pull request URL or any argument containing `://`, because a URL selects its own repository and bypasses the configured scope. `read` and `plan save` SHALL refuse such a command before running it.

#### Scenario: PR URL for another repository

- **WHEN** `ldops read github -- gh pr view https://github.com/other/repo/pull/1` is run
- **THEN** it is refused, stating that the repository comes from the config, and nothing is run

### Requirement: API endpoints are confined to the configured repository

`gh api` and `glab api` SHALL be accepted only when the endpoint is the configured repository or a path under it: `repos/<repo>` for `github`, `projects/<URL-encoded repo>` for `gitlab` (an optional leading `/` is ignored). An endpoint outside it, `graphql`, an endpoint with a placeholder (`{owner}`, `{repo}`, `:fullpath`, `:id` and the like), or a `--hostname` option MUST be refused by `read` and `plan save`.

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

### Requirement: Allowlisted API GETs are L0

Within the configured repository, a `gh api`/`glab api` call SHALL be L0 only when its endpoint is on the built-in allowlist and it uses only read options. Allowlist: `repos/<repo>`, `repos/<repo>/vulnerability-alerts`, `repos/<repo>/automated-security-fixes` for `github`; `projects/<encoded repo>`, `projects/<encoded repo>/pipeline_schedules` for `gitlab`. Any other in-scope call MUST be L2.

#### Scenario: Security settings read

- **WHEN** `github` is configured with `repo = "acme/myapp"` and the gateway classifies `gh api repos/acme/myapp/vulnerability-alerts` or `gh api repos/acme/myapp --jq .security_and_analysis`
- **THEN** each is L0

#### Scenario: GitLab schedules read

- **WHEN** `gitlab` is configured with `repo = "acme/myapp"` and the gateway classifies `glab api projects/acme%2Fmyapp/pipeline_schedules`
- **THEN** it is L0

#### Scenario: Write options keep L2

- **WHEN** an allowlisted endpoint is called with `-X PUT`, `--method POST`, `-f key=value`, `-F key=value`, `--raw-field key=value`, `--field key=value`, `--input -` or `-H "X-HTTP-Method-Override: DELETE"`
- **THEN** it is L2

#### Scenario: Explicit GET stays L0

- **WHEN** the gateway classifies `gh api repos/acme/myapp/automated-security-fixes -X GET`
- **THEN** it is L0

#### Scenario: In-scope endpoint not on the allowlist

- **WHEN** the gateway classifies `gh api repos/acme/myapp/hooks`
- **THEN** it is L2

#### Scenario: Policy still tightens API reads

- **WHEN** `[policy] extra_l2 = ["gh api"]` is set
- **THEN** `gh api repos/acme/myapp/vulnerability-alerts` is L2

### Requirement: secret check and doctor report a malformed services.env

`ldops secret check` SHALL exit non-zero, naming `services.env` and the offending line number, when `services.env` is malformed as defined by the ops-approval capability, without listing partial names or querying any service. `ldops doctor` SHALL, for an enabled service-ops role whose `services.env` exists, report one check line for whether the file parses and fail it when the file is malformed. Neither command MUST print any value.

#### Scenario: secret check on a file with a dangling line

- **WHEN** `services.env` contains `C=line-one` followed by a line `line-two` and `ldops secret check` is run
- **THEN** it exits non-zero naming `services.env` and line 2, runs no service CLI, and prints neither `line-one` nor `line-two`

#### Scenario: doctor on an unclosed quote

- **WHEN** service-ops is enabled and `services.env` contains `A="line-one` with no closing quote
- **THEN** doctor prints a failed check naming `services.env` and line 1 and exits non-zero, without printing `line-one`

#### Scenario: doctor on a well-formed multi-line value

- **WHEN** service-ops is enabled and `services.env` contains a two-line value in double quotes
- **THEN** doctor reports the `services.env` parse check as passed
