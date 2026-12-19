## ADDED Requirements

### Requirement: Orchestration syncs the base without counting a return

When the integrator reports 「需同步主幹」 or the trial merge before waiting for CI conflicts, `/ship-issue` SHALL start merging the latest base in the worktree, have each side's developer resolve that side's files in sync mode, commit the merge, push normally, and go back to the integrator check. This MUST NOT be counted as a return. It SHALL abort the merge and stop for the user when a conflict cannot be resolved.

#### Scenario: Conflict synced and rechecked

- **WHEN** the developer resolves every conflicting file
- **THEN** the merge is committed and pushed without force, the stage is `integrating`, the check runs again, and no target's return count increases

#### Scenario: Fullstack conflict outside both sides

- **WHEN** a conflicting file belongs to neither the backend nor the frontend paths
- **THEN** the orchestrator resolves that file itself, because both developers' write scope excludes it

#### Scenario: Conflict cannot be resolved

- **WHEN** a developer reports that a conflict needs a decision
- **THEN** the merge is aborted, the branch stays as it was, and the user is asked

### Requirement: Upgrade steps for installed projects are documented

Each kit's setup document SHALL list which files a project installed earlier must merge by hand to get the new merge flow, and SHALL state that updating only the skills keeps working.

#### Scenario: Project updates only the skills

- **WHEN** a project reruns the installer and keeps its old `ship-issue.md`
- **THEN** the flow still runs, and the integrator's 「需同步主幹」 report states the next steps for the orchestrator

## MODIFIED Requirements

### Requirement: Orchestration has no fixed user checkpoints

`/ship-issue` SHALL run from the proposal through the merge without stopping for a fixed user checkpoint. It SHALL stop for the user only when a question cannot be resolved from the issue or code, a return limit is exceeded, a base conflict cannot be resolved in sync mode or appears in the merge run, another blocker occurs, a spec-sync exemption needs confirmation, the change is classified high risk, an ops step awaits approval, an ops step fails, or an `[OPS:pre]` task must be done by hand because its role is not enabled.

#### Scenario: Low-risk issue runs end to end

- **WHEN** a low-risk issue passes every pre-PR and PR check on the first try
- **THEN** `/ship-issue` opens the PR, archives, and merges without asking the user anything after the initial parameters

#### Scenario: Spec-sync exemption needs confirmation

- **WHEN** the integrator check passes only because `handoff.md` declares a spec-sync exemption
- **THEN** the orchestrator asks the user to confirm each exemption before continuing, and sends the side back to its developer when the user rejects one

#### Scenario: Ops step needs approval

- **WHEN** a change has `[OPS]` tasks and the ops agent returns a plan with L1 or L2 steps
- **THEN** the orchestrator stops only to ask the user which steps to approve, and continues without further questions after the approved plan runs successfully

### Requirement: Orchestration runs four checks on the opened PR

After the integrator opens the PR, `/ship-issue` SHALL: trial-merge the latest base and then wait in segments for the PR's CI checks to finish; run the built-in `/code-review` on the branch range; run the built-in `/security-review` when the diff matches a high-risk file pattern; and have the reviewer rate every `/code-review` and `/security-review` finding. Findings SHALL be recorded in `review.md` and posted to the PR as one comment.

#### Scenario: CI fails

- **WHEN** a required PR check fails
- **THEN** the failure is recorded as a return to the developer of the side the failing check belongs to, counted under the shared per-target limit

#### Scenario: Repository has no CI

- **WHEN** the PR reports no checks
- **THEN** the run records that CI was skipped and continues

#### Scenario: PR code-review effort bounded

- **WHEN** `/ship-issue` runs the built-in `/code-review`
- **THEN** it states the effort level explicitly, raises it to `high` when high-risk files are present, and never uses `max`/`ultra`, `--fix`, or `--comment`

#### Scenario: Security review skipped for ordinary changes

- **WHEN** no changed path matches a high-risk file pattern
- **THEN** `/security-review` is not run and `review.md` records it as not applicable

#### Scenario: Base conflicts before waiting for CI

- **WHEN** the latest base conflicts with the branch after the PR was opened
- **THEN** the orchestrator syncs the base first instead of waiting for CI that will not start

### Requirement: Review rounds converge

From the second review round of a change, `/ship-issue` SHALL limit the reviewer and `/code-review` to the changes made since the last reviewed commit, and SHALL pass the earlier rounds' findings so that the same finding is not reported again. The reviewer SHALL report all occurrences of the same kind of defect in one round.

#### Scenario: Second round after a return

- **WHEN** a developer fixes a returned finding and the change is reviewed again
- **THEN** the review scope is the diff from the last reviewed commit to the new head, and findings already recorded in earlier rounds are not reported again

#### Scenario: Base merged between two rounds

- **WHEN** the base was merged into the branch after the last reviewed commit
- **THEN** the review scope is limited to the files this branch changed relative to the base, so files changed only by the base are not reviewed

### Requirement: Orchestration archives and merges after the PR checks

When the PR checks pass and any required high-risk approval is given, `/ship-issue` SHALL dispatch the integrator to archive and then to merge the single PR, and the run SHALL end with a report of the merged PR, the risk level, the PR notes, the ops list when the change has `[OPS]` tasks, and a reminder to remove the worktree.

#### Scenario: Both sides merge

- **WHEN** the archive succeeds and the branch carrying both the backend and frontend changes passes the simulated merge queue
- **THEN** the one PR containing both sides is merged and the user receives one final report

#### Scenario: Merge blocked

- **WHEN** the integrator reports a base conflict, a check failure, a lock timeout, or a base that keeps moving during the merge run
- **THEN** the orchestrator stops and reports to the user without merging

#### Scenario: Final report lists ops tasks

- **WHEN** a change with `[OPS]` tasks reaches the final report
- **THEN** the report lists every `[OPS]` task with its result (executed, done by hand, left for the user, or failed), its plan id when one exists, and how to read its audit record
