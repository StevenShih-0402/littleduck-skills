## ADDED Requirements

### Requirement: Orchestration resumes an interrupted issue

Before choosing a code or branch, `/ship-issue` SHALL detect existing progress of the issue and, when it is resumable, continue from the reported step with the existing change-id and branch. It MUST NOT commit, stash, restore or delete anything to make a run resumable. When the last commit is less than 15 minutes old, it SHALL ask the user whether the previous session is closed.

#### Scenario: Rerun after the session was closed

- **WHEN** the user reruns `/ship-issue` for an issue whose status block says `integrating` and whose worktree is clean
- **THEN** the run continues from the integrator check without creating a new worktree or proposal

#### Scenario: Progress cannot be resumed safely

- **WHEN** the worktree has uncommitted changes, has diverged from its remote, or is in the middle of a merge
- **THEN** the run stops and reports the reason and files to the user

#### Scenario: Issue already merged

- **WHEN** the PR of the issue is merged and no post-merge ops task is pending
- **THEN** the run reports that the issue is done and dispatches no agent

### Requirement: Records are written to one file per issue

Each kit's `CLAUDE.md` template SHALL contain a `## 片段檔` section that places decision and changelog records in a file named after the issue, lists the aggregated files that are not edited directly, and states that the version changes only in a release. A project SHALL be able to opt out by removing the section.

#### Scenario: Two issues record decisions in parallel

- **WHEN** two branches each add a decision record for their own issue
- **THEN** merging both branches produces no conflict

### Requirement: Fragment directories are writable by both developer roles

The fullstack write-scope hook SHALL allow both the `backend` and `frontend` roles to write under the directories listed in the optional `片段檔目錄` field of `## agent-team 設定`.

#### Scenario: Declared fragment directory

- **WHEN** the project declares `片段檔目錄：docs/decisions/` and either developer role writes `docs/decisions/ENG-1.md`
- **THEN** the hook exits 0, while `docs/DECISIONS.md` still exits 2

#### Scenario: Field not declared

- **WHEN** the field is absent
- **THEN** writes outside the role's subdirectory and the change directory are denied as before

### Requirement: Upgrade steps cover fragment files, the heavy-command queue and resuming

Each kit's setup document SHALL state what an installed project gets from rerunning the installer, which files must be merged by hand for the rest, what happens when they are not merged, and how to move from an aggregated decision file to fragment files.

#### Scenario: Project updates only the skills

- **WHEN** a project reruns the installer and keeps its old `ship-issue.md` and `CLAUDE.md`
- **THEN** heavy commands queue, records are written as before, and an existing branch still stops the run
