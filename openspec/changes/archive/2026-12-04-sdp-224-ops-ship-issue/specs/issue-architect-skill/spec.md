# Spec Delta

## MODIFIED Requirements

### Requirement: Inputs come from the orchestrator and are never guessed

`issue-architect` SHALL take the primary issue, sub-issues, code, label, branch, change-id, affected sides, the worktree path and the ops state of each role from the dispatching prompt, and read the structure, subdirectories or side from the repository `CLAUDE.md` `## agent-team 設定`. It MUST stop and report when any is missing. It MUST NOT ask the user directly; anything needing a user decision SHALL be returned as an open question.

#### Scenario: Missing worktree path

- **WHEN** the prompt gives no worktree path
- **THEN** the skill stops and reports the missing parameter without creating any change directory

#### Scenario: Missing structure declaration

- **WHEN** the repository `CLAUDE.md` has no `## agent-team 設定` section
- **THEN** the skill stops and reports the missing declaration without creating any change directory

#### Scenario: Ambiguous requirement

- **WHEN** the issue does not state which existing endpoint should change
- **THEN** the skill returns the question in its open-questions list instead of writing an assumption into the proposal

#### Scenario: Missing ops state

- **WHEN** the prompt does not state the ops state (not installed, or each role's state)
- **THEN** the skill stops and reports the missing parameter without creating any change directory

### Requirement: Tasks are tagged by side and design carries diagrams

Every task line SHALL start with `[BE]`, `[FE]` or an ops tag `[OPS:pre|post][service-ops|host-ops]`, all in the one `tasks.md`. In `fullstack`, `[BE]` tasks SHALL come before the `[FE]` tasks that depend on them, because developers run in that order; in `single-side`, every non-ops task SHALL carry the declared side's tag.

#### Scenario: Untagged task

- **WHEN** the skill drafts a task without a side tag
- **THEN** it is not written that way; every line in `tasks.md` begins with its tag

#### Scenario: Single-side frontend project

- **WHEN** the repository declares `結構: single-side` and `端: frontend`
- **THEN** every task in `tasks.md` that is not an ops task begins with `[FE]`

## ADDED Requirements

### Requirement: Architect writes ops tasks only when ops is installed

When the ops state is not "not installed" and the change needs a new environment variable, CI secret or variable, DNS record, new service or deployment, the skill SHALL write `[OPS:<phase>][<role>]` tasks in a final ops section of `tasks.md`. `pre` SHALL be used for what CI needs before the PR opens; `post` for what must follow the merge. It MUST NOT write `[OPS]` tasks when ops is not installed.

#### Scenario: New CI secret and host variable

- **WHEN** the issue adds `EXPORT_BUCKET` read by the app and by a CI job, and both roles are installed
- **THEN** `tasks.md` has an `[OPS:pre][service-ops]` task to set the CI secret and an `[OPS:post][host-ops]` task to push the variable, deploy and run the health check

#### Scenario: Ops not installed

- **WHEN** the ops state is "not installed" and the issue adds a new environment variable
- **THEN** `tasks.md` has no `[OPS]` task, and the variable is mentioned in `design.md` as a deployment note

#### Scenario: Deployment carries a health check

- **WHEN** the skill writes an `[OPS:post][host-ops]` task that deploys
- **THEN** the same task names the health check to run after the deployment

### Requirement: Ops tasks for a disabled role carry a manual command

When an `[OPS]` task's role is disabled, the task line SHALL include one complete single-line command the user can run by hand. The command MUST NOT contain a secret value; it SHALL read the value from stdin or from a file the user controls. Tasks for an enabled role SHALL describe the target and intent only.

#### Scenario: GitHub secret with Replica disabled

- **WHEN** `service-ops` is disabled and the change needs the GitHub Actions secret `DEPLOY_KEY`
- **THEN** the task line ends with a command such as `gh secret set DEPLOY_KEY --repo <owner/name> < <path to value file>` and contains no secret value

#### Scenario: Enabled role

- **WHEN** `host-ops` is enabled with host `production`
- **THEN** the task names `production` and what must change, without a shell command
