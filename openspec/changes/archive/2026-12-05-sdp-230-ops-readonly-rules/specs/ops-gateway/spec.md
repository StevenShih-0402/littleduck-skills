# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
