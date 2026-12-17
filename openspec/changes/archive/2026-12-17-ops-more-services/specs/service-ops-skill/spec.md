# Spec Delta

## MODIFIED Requirements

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
