# Spec Delta

## MODIFIED Requirements

### Requirement: Plans are saved only after gateway re-classification

`ldops plan save <file>` SHALL parse a TOML plan of `[[steps]]` (each with `id`, `target`, `action` and the action's fields), re-classify every step with the gateway's own rules, record each step's tier as the stricter of the declared and gateway tier, store the plan in the state directory outside the repository, and print a plan id with every step's tier. A step whose `target` is not an enabled target (host or service) of the plan's role MUST make the whole plan rejected.

#### Scenario: Plan saved with stricter tier

- **WHEN** a plan declares step `s1` as L0 with `command = ["docker", "compose", "restart", "api"]`
- **THEN** `plan save` stores `s1` as L1 and prints the plan id with `s1` L1

#### Scenario: Disabled host rejected

- **WHEN** a plan step targets `staging` and `[hosts.staging] enabled = false`
- **THEN** `plan save` exits non-zero, names `staging`, and stores nothing

#### Scenario: Disabled service rejected

- **WHEN** a plan with `role = "service-ops"` has a step targeting `gitlab` and `[services.gitlab] enabled = false`
- **THEN** `plan save` exits non-zero, names `gitlab`, and stores nothing

## ADDED Requirements

### Requirement: A plan belongs to exactly one role

A plan MAY set a top-level `role` of `host-ops` or `service-ops`; a plan without `role` SHALL be treated as `host-ops`. `plan save`, `plan show`, `approve` and `run` SHALL load the configuration of the plan's role and MUST refuse when that role is not enabled. A step whose target belongs to another role MUST make the whole plan rejected.

#### Scenario: Existing host plan without role

- **WHEN** a plan has no `role` and its steps target the enabled host `production`
- **THEN** `plan save` accepts it as a host-ops plan, as before

#### Scenario: Mixed targets rejected

- **WHEN** a plan sets `role = "service-ops"` and one step targets the host `production`
- **THEN** `plan save` exits non-zero, names the step, and stores nothing

#### Scenario: Role disabled after save

- **WHEN** a service-ops plan was saved and `ops/service-ops.toml` is then set to `enabled = false`
- **THEN** `approve` and `run` for that plan exit non-zero and nothing is executed

### Requirement: Secrets are injected through stdin by reference

An `exec` step of a service-ops plan MAY set `stdin_secret = "<NAME>"`. At `run` the gateway SHALL read `NAME` from `<secrets.path>/services.env` (outside the repository) and pass its value to the command on standard input. `plan save` MUST reject the plan when `NAME` is not defined there, when `[secrets]` is not configured or resolves inside the repository, or when `stdin_secret` is used in a host-ops plan.

#### Scenario: Same secret to two services

- **WHEN** `services.env` contains `DEPLOY_KEY=s3cr3t-value` and an approved plan has `gh secret set DEPLOY_KEY` and `woodpecker-cli repo secret add --name DEPLOY_KEY --value @/dev/stdin`, both with `stdin_secret = "DEPLOY_KEY"`
- **THEN** `run` gives `s3cr3t-value` to each command on standard input
- **AND** `s3cr3t-value` appears in neither argv, the printed output, the stored plan, `plan show`, nor `audit.jsonl`

#### Scenario: Unknown secret name

- **WHEN** a step sets `stdin_secret = "MISSING_KEY"` and `services.env` has no such name
- **THEN** `plan save` exits non-zero naming `MISSING_KEY` and stores nothing, without printing any value

### Requirement: Plans must not carry literal secret values

`plan save` MUST reject a service-ops step whose `command` passes a value through a secret-value option (`gh … --body`/`-b`, `glab variable … --value`/`-v`, `woodpecker-cli … --value` with anything other than `@/dev/stdin`), so secret values can enter a command only through `stdin_secret`.

#### Scenario: Literal value in argv

- **WHEN** a step has `command = ["gh", "secret", "set", "DEPLOY_KEY", "--body", "abc"]`
- **THEN** `plan save` exits non-zero, names the step, states that secrets must use `stdin_secret`, and stores nothing

### Requirement: Approval of a secret step binds to the secret's current value

For a step with `stdin_secret`, the approved content hash SHALL also cover a digest of the referenced secret's current value, so that changing the value in `services.env` after approval makes `run` refuse the step; neither the value nor a reversible form of it SHALL be stored in the approval record.

#### Scenario: Secret changed after approval

- **WHEN** a step with `stdin_secret = "DEPLOY_KEY"` is approved and `DEPLOY_KEY` is then changed in `services.env`
- **THEN** `run` refuses the step because the content no longer matches the approval, and nothing is sent to the service
