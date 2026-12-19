## ADDED Requirements

### Requirement: Proposals leave version bumps to releases

When the project's `CLAUDE.md` has a `## 片段檔` section, the architect SHALL place record-keeping tasks in the issue's own fragment file and MUST NOT plan a version bump or an edit to an aggregated record file unless the issue is a release.

#### Scenario: Feature issue in a project with fragment files

- **WHEN** the architect drafts `tasks.md` for a feature
- **THEN** no task bumps the version or edits the aggregated files
