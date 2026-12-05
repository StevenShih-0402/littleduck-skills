# Spec Delta

## MODIFIED Requirements

### Requirement: Service references document commands and tiers per service

The skill SHALL provide `references/github.md`, `gitlab.md`, `cloudflare.md` and `woodpecker.md`, each listing the supported commands in argv form with their tier, the scope argument the gateway adds, how a secret is passed through stdin where applicable, and the CLI version the reference was written against.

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
