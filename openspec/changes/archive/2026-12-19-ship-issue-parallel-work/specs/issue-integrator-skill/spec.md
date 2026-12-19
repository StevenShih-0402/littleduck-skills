## ADDED Requirements

### Requirement: Heavy commands run one at a time per machine

The skill SHALL ship a script that runs a command while holding one lock shared by every project of the same user, and role skills SHALL run heavy commands (tests, type checks, builds, mutation tests, or what the project's `## 重型指令` lists) through it. The lock MUST be released when the holder ends for any reason. The command's exit code SHALL pass through, and the last output line SHALL state whether the result comes from the command or from the queue.

#### Scenario: Two projects run tests together

- **WHEN** a second project starts a heavy command while the first one is still running
- **THEN** the second command starts only after the first one ends

#### Scenario: Holder is killed

- **WHEN** the process holding the lock is killed
- **THEN** the next waiter gets the lock without any manual cleanup

#### Scenario: Waiting times out

- **WHEN** the lock is not free before the waiting limit
- **THEN** the command is not run, the output names the current holder, and the run is not recorded as a failed check or a return

#### Scenario: Lock cannot be used

- **WHEN** the lock file cannot be created or no locking tool exists
- **THEN** the command still runs and the last line says it ran without the lock

### Requirement: Long heavy commands are waited for in segments

The lock script SHALL support running in the background with the output written to a file, and a separate wait command that returns within one tool call, distinguishing success, failure, still running, and a runner that no longer exists.

#### Scenario: Command outlasts one tool call

- **WHEN** the command is still running at the end of a wait
- **THEN** the wait reports it as still running and can be repeated until the result is available

#### Scenario: Runner died

- **WHEN** the background runner was killed before writing its last line
- **THEN** the wait reports an invalid result instead of waiting until the limit

### Requirement: Existing progress of an issue is detected by a script

The skill SHALL ship a script that reads the branches, worktrees, PR, status block and `tasks.md` of an issue and reports one of: new, resumable with the orchestration step, already merged, or must stop with the reason. Apart from fetching, it MUST NOT change the repository.

#### Scenario: Interrupted during implementation

- **WHEN** the worktree is clean, in sync with its remote branch, and the stage is `backend`
- **THEN** the script reports the implementation step with the change-id, branch and worktree

#### Scenario: Uncommitted changes

- **WHEN** the worktree of a committed change has uncommitted files
- **THEN** the script reports that the run must stop, lists the files, and leaves them untouched

#### Scenario: Branch diverged

- **WHEN** the local branch is behind or diverged from its remote branch
- **THEN** the script reports that the run must stop

#### Scenario: Worktree is gone

- **WHEN** the branch exists but its worktree does not
- **THEN** the script prints the command that rebuilds the worktree from the branch

### Requirement: Check rejects edits to aggregated record files

When the project's `CLAUDE.md` has a `## 片段檔` section, the integrator check SHALL fail a change that edits a file listed there as not edited directly, or that bumps the version, unless `tasks.md` states that the change is a release or converts old records.

#### Scenario: Developer appends to the aggregated file

- **WHEN** a non-release change edits `docs/DECISIONS.md` in a project that uses fragment files
- **THEN** the check returns the change to the side that edited it
