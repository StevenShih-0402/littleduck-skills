# Spec Delta

## MODIFIED Requirements

### Requirement: Plans must not carry literal secret values

`plan save` MUST reject a service-ops step (including its rollback actions) whose `command` passes a value through a secret-value option (`gh … --body`/`-b`, `glab variable … --value`/`-v`, `woodpecker-cli … --value` with anything other than `@/dev/stdin`) or through a positional argument beyond the secret's name (`gh secret set` and `glab variable set|update` take only the name; `woodpecker-cli repo secret add|update` take none), so secret values can enter a command only through `stdin_secret`. The rejection message MUST NOT repeat the value.

#### Scenario: Literal value in argv

- **WHEN** a step has `command = ["gh", "secret", "set", "DEPLOY_KEY", "--body", "abc"]`
- **THEN** `plan save` exits non-zero, names the step, states that secrets must use `stdin_secret`, and stores nothing

#### Scenario: Literal value as a positional argument

- **WHEN** a step has `command = ["glab", "variable", "set", "DEPLOY_KEY", "s3cr3t-value"]`
- **THEN** `plan save` exits non-zero, names the step, states that secrets must use `stdin_secret`, does not print `s3cr3t-value`, and stores nothing

#### Scenario: Boolean flag before the name does not hide the value

- **WHEN** a step has `command = ["glab", "variable", "set", "-p", "DEPLOY_KEY", "s3cr3t-value"]`
- **THEN** `plan save` rejects the step the same way, because `-p` (`--protected`) takes no value and both `DEPLOY_KEY` and `s3cr3t-value` count as positional arguments

#### Scenario: Name only with stdin_secret

- **WHEN** a step has `command = ["glab", "variable", "set", "DEPLOY_KEY", "--masked", "--description", "deploy key"]` and `stdin_secret = "DEPLOY_KEY"`
- **THEN** `plan save` accepts the step, because `deploy key` is the value of `--description` and `DEPLOY_KEY` is the only positional argument
