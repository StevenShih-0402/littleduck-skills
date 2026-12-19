## ADDED Requirements

### Requirement: Fragment files take precedence over aggregated records

The conventions document SHALL state that, in a project with a `## 片段檔` rule, decision and changelog records go to the issue's own file, aggregated files are not edited directly, and the version changes only in a release.

#### Scenario: Single-person flow in such a project

- **WHEN** `/issue-processor` implements a change in a project with a `## 片段檔` section
- **THEN** it writes the issue's own fragment file and does not bump the version
