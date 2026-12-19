# backend-processor-skill Specification

## Purpose

提供多 Agent 流程中後端實作棒的通用 skill：依 OpenSpec 交接資料在 worktree 的後端子目錄逐項實作、可中斷接續，並附帶編輯後自動 lint 的 hook。

## Requirements

### Requirement: Inputs are verified before any implementation

`backend-processor` SHALL read the change's `proposal.md`, `design.md`, `openapi.yaml`, `tasks.md`, `handoff.md` and `specs/` from the worktree, and the backend subdirectory from the repository `CLAUDE.md` `## agent-team 設定` (the repository root when single-side). It MUST stop and report without editing code when any is missing or `handoff.md` has no `## 狀態` block. When `.linear.md` exists its `branch` MUST match the current branch; otherwise the current branch MUST NOT be the default branch.

#### Scenario: Missing openapi draft

- **WHEN** the change directory has no `openapi.yaml`
- **THEN** the skill reports the missing file and makes no code change

#### Scenario: No issue handoff file

- **WHEN** the change has no `.linear.md` and the worktree is on a non-default branch
- **THEN** the skill proceeds and takes the issue identifier from the change-id prefix

#### Scenario: Old handoff without status block

- **WHEN** `handoff.md` lacks a `## 狀態` block
- **THEN** the skill stops and tells the user to add it following the current `handoff-template.md`

#### Scenario: Structure not declared

- **WHEN** the repository `CLAUDE.md` has no `## agent-team 設定` section
- **THEN** the skill stops and reports the missing declaration without editing code

### Requirement: Work resumes safely after interruption

On start, the skill SHALL stop when the worktree has uncommitted changes (listing them and flagging migration files) or the branch is behind or diverged from its remote; it SHALL push first when only ahead. It SHALL re-run the verification of the last checked `[BE]` task and uncheck it on failure. It MUST NOT stash, reset, discard or commit leftover changes on its own.

#### Scenario: Half-written migration left behind

- **WHEN** the worktree has an uncommitted file under a `migrations/` directory
- **THEN** the skill stops, lists the file marked as a migration, and leaves it untouched

#### Scenario: Last task no longer passes

- **WHEN** the last checked `[BE]` task's verification fails on restart
- **THEN** that task is unchecked, the failure is written to the status block's pause reason, and work restarts from that task

#### Scenario: Interrupted during wrap-up

- **WHEN** all `[BE]` tasks are checked but the status block's stage is not `integrating`
- **THEN** the skill resumes from testing and hand-off without re-implementing tasks

### Requirement: Each task is committed and pushed on its own

For each `[BE]` task the skill SHALL verify, check it in `tasks.md` with a one-line note, update the status block, stage only the listed paths, commit as `wip(<ISSUE-ID>): <task number> <summary>`, and push. A model change and its migration MUST be in the same commit. The skill MUST NOT use `git add -A`/`git add .`, `--no-verify`, or force push.

#### Scenario: Task completed

- **WHEN** task 2.1 passes its verification
- **THEN** a commit `wip(ENG-200): 2.1 …` containing the task's files, `tasks.md` and `handoff.md` is pushed
- **AND** `git status --porcelain` is empty afterwards

#### Scenario: Push rejected

- **WHEN** the push fails
- **THEN** the skill stops, records "commit 尚未推送" as the pause reason, and does not force push

### Requirement: Stack-specific commands come from the project

Test, lint, schema generation and migration commands SHALL be taken from the project's `CLAUDE.md` or the change's `design.md`; when absent the skill MUST ask the user. When migrations are added it SHALL verify they apply forward and backward.

#### Scenario: Project documents a containerized test command

- **WHEN** the project's `CLAUDE.md` states tests run inside a container with a given command
- **THEN** the skill runs tests with that command rather than a host `pytest`

### Requirement: OpenAPI is finalized from the implementation

Before hand-off the skill SHALL make the change's single `openapi.yaml` match the implemented API in place and note changed fields in `handoff.md`. It MUST NOT copy `openapi.yaml` to another change directory.

#### Scenario: Draft differs from implementation

- **WHEN** the implemented response field name differs from the draft
- **THEN** `openapi.yaml` is updated to the implementation and `handoff.md` names the changed field
- **AND** no other copy of `openapi.yaml` is written

### Requirement: Specs are synced within the task

When `openspec/spec-sync.yaml` exists, a task that changes code matched by a rule SHALL, in the same task, write or update the change's delta for a `capability` target or update the document itself for a `spec_dir` target. It MUST NOT edit main specs under `openspec/specs/` directly. When the rule's exemption description applies, it SHALL instead write one exemption line per target in `handoff.md`'s backend section for the final gate to confirm.

#### Scenario: Capability code changed

- **WHEN** a task edits a path mapped to capability `apps/billing`
- **THEN** the same task's commit includes `openspec/changes/<change-id>/specs/apps/billing/spec.md`
- **AND** `openspec/specs/apps/billing/spec.md` is not modified

#### Scenario: Deployment file changed

- **WHEN** a task edits a path mapped to a `spec_dir` target
- **THEN** the same task's commit includes the mapped document, or `handoff.md` contains an exemption line for that target

### Requirement: Hand-off leaves a clean, synced state

The skill SHALL finish by appending a backend section to `handoff.md`, setting the status block's stage to `frontend` when the structure is fullstack and `tasks.md` has `[FE]` tasks, otherwise to `integrating`, and pushing so the worktree is clean and not ahead. It MUST NOT open a PR, archive, edit `proposal.md`, or edit files outside the backend subdirectory and the change directory.

#### Scenario: Normal completion

- **WHEN** all `[BE]` tasks are done, tests pass, and `tasks.md` has no `[FE]` tasks
- **THEN** the stage is `integrating`, no PR exists for the branch from this skill, and the change is not archived

#### Scenario: Fullstack hand-off to frontend

- **WHEN** all `[BE]` tasks are done in a fullstack repository and `tasks.md` has `[FE]` tasks
- **THEN** the stage is `frontend`, the next step names the first `[FE]` task, and the worktree is clean and pushed

### Requirement: Post-edit lint hook

The skill SHALL ship a PostToolUse hook script that lints only the single edited `.py` file, using `LITTLEDUCK_LINT_CMD` when set, otherwise an auto-detected linter, and does nothing when none is found. It MUST exit 2 with the lint output on failure and MUST NOT run format or fix commands.

#### Scenario: Lint failure is fed back

- **WHEN** an edited `.py` file fails lint
- **THEN** the hook exits 2 and prints the tail of the lint output

#### Scenario: Non-Python file

- **WHEN** an edited file is not `.py`
- **THEN** the hook exits 0 without running anything

#### Scenario: No linter available

- **WHEN** `LITTLEDUCK_LINT_CMD` is unset and no supported linter is detected
- **THEN** the hook exits 0

#### Scenario: Model edited

- **WHEN** `models.py` is edited and lint passes
- **THEN** the hook prints a migration reminder and exits 0

#### Scenario: Lint config in the backend subdirectory

- **WHEN** `backend/pyproject.toml` has `[tool.ruff]`, and `backend/app/views.py` is edited
- **THEN** the lint command runs in `backend/` with the path `app/views.py`

### Requirement: Backend lint hook runs in the nearest lint root

The backend post-edit lint hook SHALL run the lint command in the nearest ancestor directory of the edited file, up to the git root, that has an executable `pants` or a `pyproject.toml` with `[tool.ruff]`, passing the file path relative to that directory, and SHALL use the git root when no ancestor qualifies.

#### Scenario: Ruff config only at the git root

- **WHEN** `backend/pyproject.toml` has no `[tool.ruff]`, the root `pyproject.toml` has it, and `backend/app/views.py` is edited
- **THEN** the lint command runs in the git root with the path `backend/app/views.py`

### Requirement: Backend lint hook reminds about migrations

When the edited file is a model file (`models.py` or a file under a `models/` directory), the backend post-edit lint hook SHALL print a reminder to check for a needed migration, without changing its exit status.

#### Scenario: Model file under a models directory

- **WHEN** `app/models/order.py` is edited and lint passes
- **THEN** the hook prints a migration reminder and exits 0

### Requirement: Sync mode resolves base conflicts only

When dispatched in 「同步主幹模式」, `backend-processor` SHALL resolve only the conflicting files listed in the prompt inside the merge already in progress, run its side's tests and lint, and stage those files. It MUST NOT commit, push, abort the merge, tick tasks, or change the stage. It SHALL stop and report when a conflict needs a product decision.

#### Scenario: Conflict where both sides are kept

- **WHEN** both the base and the branch added an entry to the same list
- **THEN** both entries are kept, the file is staged, and the report says how it was resolved

#### Scenario: No merge in progress

- **WHEN** the skill is dispatched in sync mode but the worktree has no merge in progress
- **THEN** it stops and reports without changing any file

#### Scenario: Conflict needs a decision

- **WHEN** the base and the branch changed the same behavior in incompatible ways and the proposal does not say which wins
- **THEN** the skill leaves the file unresolved and reports the two versions

### Requirement: Heavy commands and records follow the shared rules

The backend developer SHALL run heavy commands through the shared queue described in the integrator skill, and, when the project's `CLAUDE.md` has a `## 片段檔` section, SHALL write records to the issue's own file. It MUST NOT edit aggregated record files or bump the version unless `tasks.md` states that the change is a release.

#### Scenario: Tests of two issues at the same time

- **WHEN** the developer runs the tests while another task on the machine runs a heavy command
- **THEN** the tests wait for that command to end before they start

#### Scenario: Queue script missing

- **WHEN** the queue instructions are not installed in the project
- **THEN** the command runs directly and the work continues
