## ADDED Requirements

### Requirement: Heavy commands and records follow the shared rules

The frontend developer SHALL run heavy commands through the shared queue described in the integrator skill, and, when the project's `CLAUDE.md` has a `## 片段檔` section, SHALL write records to the issue's own file. It MUST NOT edit aggregated record files or bump the version unless `tasks.md` states that the change is a release.

#### Scenario: Tests of two issues at the same time

- **WHEN** the developer runs the tests while another task on the machine runs a heavy command
- **THEN** the tests wait for that command to end before they start

#### Scenario: Queue script missing

- **WHEN** the queue instructions are not installed in the project
- **THEN** the command runs directly and the work continues
