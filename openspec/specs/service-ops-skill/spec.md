# service-ops-skill Specification

## Purpose

`service-ops` skill：外部服務操作 Agent（Replica）的流程步驟與 references，規定它只經網關觀察 GitHub、GitLab、Cloudflare、Woodpecker，以計畫回報需要的變更，秘密只以名稱引用。

## Requirements

### Requirement: Service-ops work starts with an enablement check

The `service-ops` skill SHALL make the agent run `ldops status service-ops` as its first step and, when service-ops is not enabled or the requested service is not among the available services, report that with the enablement instructions and stop without any other command.

#### Scenario: Not enabled

- **WHEN** the agent follows `service-ops` in a project without `ops/service-ops.toml`
- **THEN** its only gateway call is `ldops status service-ops` and its report states service-ops is not enabled and how to enable it

#### Scenario: Service disabled

- **WHEN** `ops/service-ops.toml` is enabled with `[services.gitlab] enabled = false` and the agent is asked to change a GitLab variable
- **THEN** the agent reports that `gitlab` is disabled and makes no further gateway call

### Requirement: Service plan mode only observes and produces a plan

In plan mode the skill SHALL let the agent run only `status`, `doctor`, `read`, `secret check`, `audit` and `plan show`, and SHALL have it report the observed state and, for any needed change, a complete TOML plan with top-level `role = "service-ops"` that the main conversation can save with `ldops plan save` unchanged. Each changing step SHALL carry `why`, expected tier, `verify` and `rollback`, and `diff` for L2. The agent MUST NOT save or approve the plan.

#### Scenario: Secret missing on a service

- **WHEN** `ldops secret check` shows `DEPLOY_KEY` exists in `services.env` but not on GitHub or Woodpecker
- **THEN** the report contains a plan with one L2 step per service, each using `stdin_secret = "DEPLOY_KEY"`, and the agent does not run any changing command

### Requirement: Secrets are referenced by name only

The skill SHALL state that the agent never reads, asks for, prints or writes a secret value: plan steps reference secrets only through `stdin_secret`, values never appear in `command`, and a secret missing from `services.env` is reported for the user to add outside the repository.

#### Scenario: Secret not in services.env

- **WHEN** the requested secret `SENTRY_DSN` is not listed by `ldops secret check`
- **THEN** the agent reports that the user must add `SENTRY_DSN` to the secrets directory's `services.env`, and produces no step with a literal value

### Requirement: Service execution mode only runs the approved plan

In execution mode the skill SHALL have the agent receive a plan id, run only `ldops plan show <plan-id>` and `ldops run <plan-id>` (optionally `--step`), never edit or re-create the plan, and report each step's result, verification, any rollback and any refusal. When the gateway refuses a step the agent SHALL stop and report instead of retrying in another form.

#### Scenario: Step refused during execution

- **WHEN** `ldops run p-1` refuses step `s2` as expired
- **THEN** the agent reports the refusal and the steps already executed, and makes no further gateway call to change a service

### Requirement: Service references document commands and tiers per service

The skill SHALL provide `references/github.md`, `gitlab.md`, `cloudflare.md`, `woodpecker.md`, `jenkins.md` and `r2.md`, each listing the supported commands in argv form with their tier, the scope argument the gateway adds, how a secret is passed through stdin where applicable, and the CLI version the reference was written against.

#### Scenario: Setting a GitHub Actions secret

- **WHEN** the agent reads `references/github.md` to plan setting a repository secret
- **THEN** it finds the step form `command = ["gh", "secret", "set", "<名稱>"]` with `stdin_secret`, tier L2, a `verify` of `gh secret list`, and a note that `--repo` is added by the gateway

#### Scenario: Test DNS record

- **WHEN** the agent reads `references/cloudflare.md` to add and then delete a DNS record
- **THEN** it finds the `cf dns create` and `cf dns delete` argv forms, both L2, with `cf dns list` as the L0 verification

#### Scenario: Reading a GitLab job log

- **WHEN** the agent reads `references/gitlab.md` to check how many tests an e2e job ran
- **THEN** it finds `["glab", "ci", "trace", "<job-id>"]` as L0 with a note that a job must be given, the output is masked and truncated to head and tail, and a running job stops at the timeout
- **AND** the reference states the glab version it was checked against with `--help`

#### Scenario: Reading repository security settings

- **WHEN** the agent reads `references/github.md` to check Dependabot alerts and security fixes
- **THEN** it finds the L0 `gh api` allowlist with the endpoints written for the configured repo, the read options allowed, and that other in-scope endpoints are L2 while endpoints outside the repo, placeholders, `graphql` and `--hostname` are refused

#### Scenario: Checking a Jenkins deployment

- **WHEN** the agent reads `references/jenkins.md` to see whether the production job succeeded and to redeploy
- **THEN** it finds `jk build show <job> last` and `jk build log <job> last` as L0, `jk build trigger <job> --param …` as L1 with `jk build show` as verification, that the job must be in the configured `jobs`, and that credentials are not available

#### Scenario: Confirming a backup was uploaded

- **WHEN** the agent reads `references/r2.md` to confirm today's DB backup
- **THEN** it finds `rclone lsl <prefix>` as L0 with paths written relative to the configured bucket, `deletefile` as L2, and `purge` as forbidden

#### Scenario: Cleaning old GHCR versions and another repository

- **WHEN** the agent reads `references/github.md` to remove an old image version and to check a release repository's runs
- **THEN** it finds the `users|orgs/<owner>/packages/container/<name>/versions` endpoints (GET L0, DELETE of one version L2), that only packages in `packages` are reachable, and that `--repo` may name only `repo` or an `extra_repos` entry

### Requirement: Service-ops never edits code or bypasses the gateway

The skill SHALL state that the agent does not modify code, CI configuration files or `ops/` settings, does not call `gh`, `glab`, `woodpecker-cli`, `rclone`, `curl` or any program other than `ldops`, and does not pass scope arguments (repo, zone, bucket, Jenkins URL) itself, except a `--repo` naming a configured `extra_repos` entry; changes to repository files are reported back for a developer agent to make in a PR.

#### Scenario: Workflow file needs changing

- **WHEN** the agent finds that `.github/workflows/deploy.yml` must reference a new secret
- **THEN** it reports the needed file change for a developer agent and does not modify any file

### Requirement: GitHub reference documents releases and read-only repositories

`references/github.md` SHALL list `gh release list` and `gh release view` as L0, the release endpoints on the `gh api` L0 allowlist, and that a repository listed in `readonly_repos` accepts only L0 commands while anything else on it is refused as forbidden and must not be planned.

#### Scenario: Checking the latest release of a release repository

- **WHEN** the agent reads `references/github.md` to find the newest release of a configured `extra_repos` entry
- **THEN** it finds `["gh", "release", "view", "--repo", "<extra repo>"]` and `["gh", "api", "repos/<repo>/releases/latest"]` as L0

#### Scenario: Planning a change on a read-only repository

- **WHEN** the agent considers a `gh secret set` or `gh workflow run` on a repository listed in `readonly_repos`
- **THEN** the reference tells it the gateway refuses the step as forbidden, so it reports the need back instead of saving a plan
