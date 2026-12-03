# Spec Delta

## MODIFIED Requirements

### Requirement: Consistency checks

The check SHALL verify that `tasks.md` has no unchecked items except annotated env-blocked ones and `[OPS]` tasks, `openapi.yaml` matches the implemented routes, the worktree is clean and level with its remote branch, breaking changes keep the old endpoint, `proposal.md` was not changed by developers, and the spec sync gate passes as described in `spec-sync-gate`.

#### Scenario: Contract mismatch

- **WHEN** an implemented route's response field is absent from `openapi.yaml`
- **THEN** the check fails, names the route and field, and returns to the backend agent

#### Scenario: Unchecked ops task

- **WHEN** every `[BE]` and `[FE]` task is checked and an `[OPS:pre]` task is unchecked
- **THEN** the task check passes, and the report lists the `[OPS]` tasks still pending

## ADDED Requirements

### Requirement: Ticking ops tasks does not require a new check

In the finish run, a change to `tasks.md` that only ticks `[OPS]` task lines SHALL be treated like changes to `handoff.md` and `review.md`: it MUST NOT cause the "needs re-check" report.

#### Scenario: Pre-PR ops ticked before finish

- **WHEN** after the check the orchestrator ticked an `[OPS:pre]` line in `tasks.md` and committed it with `handoff.md`
- **THEN** the finish run proceeds to recut and open the PR

#### Scenario: Other task change after the check

- **WHEN** after the check a `[BE]` task line in `tasks.md` changed
- **THEN** the finish run reports "needs re-check"
