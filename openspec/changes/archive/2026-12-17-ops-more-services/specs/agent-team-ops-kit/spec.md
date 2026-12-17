# Spec Delta

## MODIFIED Requirements

### Requirement: Service example config is safe by default

`ops/service-ops.example.toml` SHALL set `enabled = false`, list the six services (`github`, `gitlab`, `cloudflare`, `woodpecker`, `jenkins`, `r2`) each with its own `enabled` switch and scope (repository or zone), name credentials only as environment variable names or CLI login state, and document `[secrets] source = "dir"` with `services.env` at a path outside the repository.

#### Scenario: Example read

- **WHEN** `ops/service-ops.example.toml` is parsed
- **THEN** it is valid TOML with top-level `enabled = false`, has `github`, `gitlab`, `cloudflare`, `woodpecker`, `jenkins` and `r2` under `services`, each new service with `enabled = false`, and no value contains a token, password, IP address or `user@host`

## ADDED Requirements

### Requirement: Setup document explains the extended services

`docs/ops-agents.md` SHALL explain, for `jenkins`, `r2` and the GitHub `packages`/`extra_repos` fields: what each enables, that Jenkins uses the built-in client with a dedicated user's API token (no Java), that R2 needs `rclone` and a bucket-scoped R2 API token, and that the GitHub token needs `read:packages` (and `delete:packages` only when version deletion is planned).

#### Scenario: Reader enabling R2 backup checks

- **WHEN** a user follows `docs/ops-agents.md` to let Replica confirm DB backups in R2
- **THEN** they find the steps to install `rclone`, create an R2 API token limited to one bucket, set `bucket`, `account_id` and the two key variable names in `[services.r2]`, and run `ldops doctor`

#### Scenario: Reader enabling Jenkins

- **WHEN** a user follows the document to enable `jenkins`
- **THEN** they find that `url` must be https, `jobs` limits what the agent can see and trigger, and that no Java installation is needed
