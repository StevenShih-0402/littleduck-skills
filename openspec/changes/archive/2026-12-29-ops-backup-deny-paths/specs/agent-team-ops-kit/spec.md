# Spec Delta

## ADDED Requirements

### Requirement: Host example config denies the .git directory

The `deny_paths` in `ops/host-ops.example.toml` SHALL include the `.git` directory of the application directory, and `docs/ops-agents.md` SHALL tell users of an existing project to add it to their own config.

#### Scenario: Example read

- **WHEN** the example config is enabled and `ldops read production -- cat /srv/myapp/.git/config` is run
- **THEN** it is refused
