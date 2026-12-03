# Spec Delta

## MODIFIED Requirements

### Requirement: Handoff template carries a status block

The kit's `handoff.md` template SHALL contain a `## 狀態` block whose fields (stage, last completed, next step, pause reason, updated by and when) are edited in place, separate from the append-only per-role log below it. Stage values SHALL be `proposal`, `backend`, `frontend`, `integrating`, `reviewing`, `ops-pre`, `pr-checking`, `awaiting-approval`, `archived` or `ops-post`. The template SHALL also contain a `## 維運紀錄` section for the ops steps.

#### Scenario: Template read

- **WHEN** the kit's `handoff-template.md` is read
- **THEN** it contains a `## 狀態` block with the five fields above the append-only log section
- **AND** its stage comment lists `reviewing`, `pr-checking` and `awaiting-approval` between `integrating` and `archived`, and does not list `ready-to-archive`

#### Scenario: Ops stages and record in the template

- **WHEN** the kit's `handoff-template.md` is read
- **THEN** its stage comment lists `ops-pre` between `reviewing` and `pr-checking` and `ops-post` after `archived`
- **AND** it contains a `## 維運紀錄` section whose rows name the task number, role, target, plan id and result

### Requirement: Orchestration has no fixed user checkpoints

`/ship-issue` SHALL run from the proposal through the merge without stopping for a fixed user checkpoint. It SHALL stop for the user only when a question cannot be resolved from the issue or code, a return limit is exceeded, a merge conflict or other blocker occurs, a spec-sync exemption needs confirmation, the change is classified high risk, an ops step awaits approval, an ops step fails, or an `[OPS:pre]` task must be done by hand because its role is not enabled.

#### Scenario: Low-risk issue runs end to end

- **WHEN** a low-risk issue passes every pre-PR and PR check on the first try
- **THEN** `/ship-issue` opens the PR, archives, and merges without asking the user anything after the initial parameters

#### Scenario: Spec-sync exemption needs confirmation

- **WHEN** the integrator check passes only because `handoff.md` declares a spec-sync exemption
- **THEN** the orchestrator asks the user to confirm each exemption before continuing, and sends the side back to its developer when the user rejects one

#### Scenario: Ops step needs approval

- **WHEN** a change has `[OPS]` tasks and the ops agent returns a plan with L1 or L2 steps
- **THEN** the orchestrator stops only to ask the user which steps to approve, and continues without further questions after the approved plan runs successfully

### Requirement: Orchestration archives and merges after the PR checks

When the PR checks pass and any required high-risk approval is given, `/ship-issue` SHALL dispatch the integrator to archive and then to merge the single PR, and the run SHALL end with a report of the merged PR, the risk level, the PR notes, the ops list when the change has `[OPS]` tasks, and a reminder to remove the worktree.

#### Scenario: Both sides merge

- **WHEN** the archive succeeds and the branch carrying both the backend and frontend changes passes the simulated merge queue
- **THEN** the one PR containing both sides is merged and the user receives one final report

#### Scenario: Merge blocked

- **WHEN** the integrator reports a rebase conflict or a check failure during the merge run
- **THEN** the orchestrator stops and reports to the user without merging

#### Scenario: Final report lists ops tasks

- **WHEN** a change with `[OPS]` tasks reaches the final report
- **THEN** the report lists every `[OPS]` task with its result (executed, done by hand, left for the user, or failed), its plan id when one exists, and how to read its audit record

## ADDED Requirements

### Requirement: Orchestration detects the ops agents before dispatching the architect

In step 0, `/ship-issue` SHALL treat a role as installed only when a file under `.claude/agents/` carries `<!-- littleduck-role: host-ops -->` or `<!-- littleduck-role: service-ops -->`, run `ldops status <role>` for each installed role, and pass each role's state (not installed, disabled, or enabled with its available targets) to the architect.

#### Scenario: Ops kit not installed

- **WHEN** no agent definition carries either ops role marker
- **THEN** the orchestrator passes "not installed" to the architect, does not run `ldops`, and skips steps 5.5 and 10.5

#### Scenario: Only Replica enabled

- **WHEN** both markers exist, `ldops status service-ops` reports enabled with `github` available, and `ldops status host-ops` reports disabled
- **THEN** the architect receives `service-ops` as enabled with target `github` and `host-ops` as disabled

### Requirement: Orchestration runs pre-PR ops tasks before opening the PR

When `tasks.md` has `[OPS:pre]` tasks, `/ship-issue` SHALL run them in step 5.5, after the pre-PR review passes and before the integrator's finish run. It SHALL set the stage to `ops-pre`, run each enabled role's tasks through the `/ops` plan, approval and execution steps, record each task in `## 維運紀錄`, tick it in `tasks.md`, and set the stage back to `reviewing` before step 6.

#### Scenario: CI secret set before the PR opens

- **WHEN** `tasks.md` has `[OPS:pre][service-ops]` to add a GitHub Actions secret and `service-ops` is enabled
- **THEN** Replica plans the secret, the user approves the L2 step, Replica runs it, and only then is the integrator dispatched to open the PR

#### Scenario: Role disabled for a pre-PR task

- **WHEN** an `[OPS:pre]` task's role is disabled
- **THEN** the orchestrator stops, shows the task's one-line manual command, and continues to step 6 only after the user replies that it is done, recording the task as done by hand

#### Scenario: Pre-PR ops step fails

- **WHEN** the gateway reports a failed or rolled-back step during step 5.5
- **THEN** the orchestrator stops, reports the step, verify output and rollback result, and does not open the PR

#### Scenario: User declines a step

- **WHEN** the user does not approve an L2 step of an `[OPS:pre]` plan
- **THEN** the orchestrator does not run that step, and asks whether to do it by hand or stop the run

### Requirement: Orchestration runs post-merge ops tasks and a health check

When `tasks.md` has `[OPS:post]` tasks, `/ship-issue` SHALL run them in step 10.5, after the merge succeeds. It SHALL set the stage to `ops-post`, run each enabled role's tasks through the `/ops` steps, and require a health check after any deployment. Tasks whose role is disabled SHALL NOT stop the run; they are listed in the final report with their one-line commands.

#### Scenario: Deploy after merge

- **WHEN** a merged change has `[OPS:post][host-ops]` to push a new `.env` variable and deploy, and `host-ops` is enabled
- **THEN** Gin plans the `.env` push, deployment and health check, the user approves, Gin runs the plan, and the final report shows the health-check result

#### Scenario: Post-merge step fails

- **WHEN** the deployment or its health check fails during step 10.5
- **THEN** the orchestrator stops and reports the failure and the gateway's rollback result, without returning the change to a developer

#### Scenario: Post-merge role disabled

- **WHEN** an `[OPS:post]` task's role is disabled
- **THEN** the orchestrator does not stop and the final report lists the task with its one-line manual command

#### Scenario: Post-merge records stay in the worktree

- **WHEN** step 10.5 updates `handoff.md` and `tasks.md`
- **THEN** the changes are written to the archived change directory in the worktree without a commit, and the final report says so

### Requirement: Projects without ops tasks keep the current flow

When the ops agents are not installed, or `tasks.md` has no `[OPS]` task, `/ship-issue` SHALL skip steps 5.5 and 10.5 entirely, add no stage, and ask the user nothing about ops.

#### Scenario: Ops installed but not needed

- **WHEN** the ops agents are enabled but the architect wrote no `[OPS]` task
- **THEN** the stage goes from `reviewing` to `pr-checking` and from `archived` to the end of the run, as before
