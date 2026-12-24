# Spec Delta

## ADDED Requirements

### Requirement: Agents are granted the Linear tools their skills call

Each kit's architect and integrator definitions SHALL list in `tools` every Linear tool named by the skills that role follows. They MUST NOT grant Linear access by a server-wide entry, and MUST NOT list tools the role does not use.

#### Scenario: Architect works without the main conversation

- **WHEN** `/ship-issue` dispatches the architect for an issue
- **THEN** the architect reads the issue and its comments, writes the analysis back and moves the issue to In Progress by itself

#### Scenario: Integrator works without the main conversation

- **WHEN** the integrator finishes an archive run
- **THEN** it updates the issue description and posts the PR comment by itself

#### Scenario: Skill starts using another tool

- **WHEN** a role's skill names a Linear tool that the kit's definition of that role does not list
- **THEN** the repository's installer test fails and names the kit, the agent and the missing tool

### Requirement: Upgrade steps cover the Linear tool rename

Each kit's setup document SHALL state that rerunning the installer updates only the skills, list the lines to change by hand in the architect and integrator definitions and in `ship-issue.md`, and give a command that confirms no retired name remains.

#### Scenario: Project with renamed agents upgrades

- **WHEN** a project whose architect is named `kururu` follows the upgrade steps
- **THEN** only the `tools` line of its architect and integrator definitions changes, and their names and role markers stay the same

#### Scenario: Project updates only the skills

- **WHEN** a project reruns the installer and keeps its old agent definitions
- **THEN** the documented check command lists the files that still contain retired names
