## ADDED Requirements

### Requirement: Sync mode resolves base conflicts only

When dispatched in 「同步主幹模式」, `frontend-processor` SHALL resolve only the conflicting files listed in the prompt inside the merge already in progress, run its side's tests and lint, and stage those files. It MUST NOT commit, push, abort the merge, tick tasks, or change the stage. It SHALL stop and report when a conflict needs a product decision.

#### Scenario: Conflict where both sides are kept

- **WHEN** both the base and the branch added an entry to the same list
- **THEN** both entries are kept, the file is staged, and the report says how it was resolved

#### Scenario: No merge in progress

- **WHEN** the skill is dispatched in sync mode but the worktree has no merge in progress
- **THEN** it stops and reports without changing any file

#### Scenario: Conflict needs a decision

- **WHEN** the base and the branch changed the same behavior in incompatible ways and the proposal does not say which wins
- **THEN** the skill leaves the file unresolved and reports the two versions
