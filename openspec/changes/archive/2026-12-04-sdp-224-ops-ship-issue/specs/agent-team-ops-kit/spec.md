# Spec Delta

## ADDED Requirements

### Requirement: Setup document explains the /ship-issue integration

`docs/ops-agents.md` SHALL explain how the ops agents join `/ship-issue`: the `[OPS:pre|post][role]` tasks the architect writes, when steps 5.5 and 10.5 run, that the user is asked only to approve ops steps, what happens when a role is disabled or the kit is not installed, and that an existing project must merge the new `ship-issue.md` and `handoff-template.md` by hand because the installer does not overwrite them.

#### Scenario: Reader using ops with /ship-issue

- **WHEN** a user with both the agent-team kit and the ops kit reads `docs/ops-agents.md`
- **THEN** they find which issue needs `[OPS:pre]` versus `[OPS:post]` tasks, where they will be asked to approve, and that a disabled role turns `[OPS:pre]` into a manual stop

#### Scenario: Upgrading an existing agent-team project

- **WHEN** a project installed an agent-team kit before this release and re-runs the installer
- **THEN** the document tells the user that `issue-architect` and `issue-integrator` are updated, and that `ship-issue.md`, `handoff-template.md` and `CLAUDE.md` are not overwritten and must be merged from the kit by hand
