## ADDED Requirements

### Requirement: Base conflicts are detected before checking and finishing

Before the checks of a check run and before the recut of a finish run, the skill SHALL trial-merge the latest base without touching the worktree. On a conflict it SHALL stop, report 「需同步主幹」 with the conflicting files, leave the stage unchanged, and MUST NOT record a return. When the base moved without conflict and no PR exists yet, the check run SHALL merge the base into the branch and push normally before checking.

#### Scenario: Conflict found before the checks

- **WHEN** a check run starts and the latest base conflicts with the branch
- **THEN** no check is executed, the report lists the conflicting files, and the return count of every target stays the same

#### Scenario: Base moved cleanly before the PR

- **WHEN** a check run starts, no PR exists, and the base moved without conflicting
- **THEN** the base is merged into the branch and the checks run against the merged result

#### Scenario: Conflict found before finishing

- **WHEN** a finish run starts and the latest base conflicts with the branch
- **THEN** nothing is recut or pushed and no PR is opened, and the skill reports 「需同步主幹」

#### Scenario: Trial merge unavailable

- **WHEN** the script is missing or the installed git cannot trial-merge
- **THEN** the skill continues as it did before this capability and notes it in the report

### Requirement: One merge run at a time per repository

A merge run SHALL hold a merge lock shared by every worktree of the repository from before it syncs the base until the PR is merged or the run stops. The lock SHALL be identified by change-id so that it spans several commands, and SHALL be renewed before each sync, push, CI wait and merge. The skill MUST release the lock on every stop, and MUST NOT take over a lock that is not stale.

#### Scenario: Second task waits

- **WHEN** a second change asks for the lock while the first change holds it and its PR is open
- **THEN** the second change waits and gets the lock only after the first releases it

#### Scenario: Same change resumes

- **WHEN** a merge run was interrupted and the same change asks for the lock again
- **THEN** it continues to hold the lock without waiting

#### Scenario: Stale lock is cleared

- **WHEN** the holder's PR is already merged or closed, or the holder has not renewed for more than 120 minutes
- **THEN** the waiting change clears the lock, reports whose lock it cleared, and acquires it

#### Scenario: Lock lost during the run

- **WHEN** a renewal finds that the lock is no longer held by this change
- **THEN** the run stops without pushing or merging and reports it

#### Scenario: Lock script missing

- **WHEN** the project has no merge-lock script
- **THEN** the merge run proceeds without a lock and says so in the report

### Requirement: CI is waited for in segments on the right commit

Waiting for CI SHALL be split into commands of about 9 minutes each, repeated up to the total limit in the repository `CLAUDE.md`. Each segment SHALL first confirm that the PR head equals the expected commit. Exceeding the total limit MUST NOT count as passing.

#### Scenario: CI outlasts one segment

- **WHEN** CI is still running at the end of a segment and the total limit is not reached
- **THEN** the skill starts another segment instead of stopping

#### Scenario: PR head not updated

- **WHEN** the PR head still differs from the expected commit after waiting for it to update
- **THEN** the wait reports an error instead of reading the old commit's checks

#### Scenario: PR became conflicting

- **WHEN** GitHub reports the PR as conflicting, so CI will not start
- **THEN** the wait ends at once and reports the conflict instead of reporting that there is no CI

### Requirement: Merge run syncs the base and merges only the verified commit

In a merge run, after the archive run, the skill SHALL merge a moved base into the branch, rerun every affected side's checks, push normally, and wait for CI. Only when all pass SHALL it merge the PR with the configured method and `--match-head-commit`. It MUST NOT rebase or force push, and SHALL stop when the base still moves after 3 verifications.

#### Scenario: Base moved and checks still pass

- **WHEN** the base gained new commits after the PR was opened and the branch with the base merged in passes its checks and CI
- **THEN** the branch is pushed without force and the PR is merged

#### Scenario: Base did not move

- **WHEN** the base has no new commits
- **THEN** the checks are not rerun and the skill goes straight to waiting for CI

#### Scenario: Merge conflict

- **WHEN** merging the latest base conflicts
- **THEN** the skill aborts the merge, leaves the branch as it was, merges nothing, releases the lock, and reports the conflicting files

#### Scenario: Checks fail after syncing

- **WHEN** the synced branch fails a check or CI
- **THEN** nothing is merged, no developer is returned to because the change is already archived, and the skill reports the failure for the user to decide

#### Scenario: PR head changed before the merge

- **WHEN** a commit that was not verified is pushed to the branch before the merge command runs
- **THEN** the merge is refused and the skill reports it

#### Scenario: Base keeps moving

- **WHEN** the base has moved again after the third verification
- **THEN** the skill stops, releases the lock, and reports that the base keeps moving

#### Scenario: Merge run before archive

- **WHEN** the prompt asks to merge but the change directory has not been archived
- **THEN** the skill stops without merging

## MODIFIED Requirements

### Requirement: Passing changes are recut, pushed with lease, and opened as PRs

In a finish run, dispatched only after the pre-PR review has passed, the skill SHALL record the current HEAD, soft-reset to the merge-base with the base branch passed in (or, when the PR already exists, to the HEAD recorded at the previous finish, so earlier commits keep their SHAs), recommit by feature following `issue-solver`, and verify `git diff <old> HEAD` is empty, restoring the old HEAD otherwise. When the PR already exists and the commits after the previous finish HEAD contain a merge commit, the skill MUST NOT recut and SHALL push normally.

#### Scenario: Lease rejected

- **WHEN** the remote branch moved since the recorded HEAD
- **THEN** the push is rejected and the skill stops without retrying with `--force`

#### Scenario: Recut changes content

- **WHEN** the recut tree differs from the old HEAD
- **THEN** the skill resets back to the old HEAD and stops

#### Scenario: Review notes carried into the PR

- **WHEN** `review.md` lists findings marked as PR notes
- **THEN** the opened or reused PR body includes those findings

#### Scenario: Finish after a PR-stage return

- **WHEN** a finish run happens while the PR already exists and `handoff.md` records the previous finish HEAD
- **THEN** only the commits after that HEAD are recut, so the previous finish HEAD stays an ancestor and later review rounds can use it as the start of their range

#### Scenario: Stage after opening the PR

- **WHEN** the finish run opens or reuses the PR
- **THEN** the stage is `pr-checking` and exactly one PR exists for the branch

#### Scenario: Merge commit after the previous finish

- **WHEN** a finish run happens while the PR exists and the base was merged into the branch after the previous finish HEAD
- **THEN** no commit is rewritten, the push is a normal push, and the base's changes do not appear inside a feature commit

## REMOVED Requirements

### Requirement: Merge run simulates a merge queue

**Reason**: 合併段改用 merge 同步主幹、一般 push，並持有合併鎖；原需求要求 rebase 與 `--force-with-lease`。
**Migration**: 由「Merge run syncs the base and merges only the verified commit」取代；專案重跑 installer 即取得新版 skill。
