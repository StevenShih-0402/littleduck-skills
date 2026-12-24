# Spec Delta

## ADDED Requirements

### Requirement: Issue skills use Linear tools the server provides

The issue flow skills and the role skills built on them SHALL read and write Linear only through tools the current Linear MCP server provides, and SHALL document the call format of each operation they need in one shared reference. They MUST NOT name the retired snake_case tools.

#### Scenario: Reading an issue

- **WHEN** `/issue-reader ENG-99` runs with the Linear MCP server connected
- **THEN** the issue's title, description, labels, parent and sub-issues are read without a tool-not-found error

#### Scenario: Writing back the analysis

- **WHEN** `issue-reader` writes the analysis and moves the issue to In Progress
- **THEN** the original description is kept above the new sections, the state changes, and no other field changes

#### Scenario: Status name missing in the team

- **WHEN** the team has no status with the expected name
- **THEN** the skill reads the team's status list, picks the closest status, and says so in its report

#### Scenario: Search for retired names

- **WHEN** the installed `.claude/` directory is searched for `mcp__linear__` followed by a lowercase letter
- **THEN** no matches are found

### Requirement: Sub-issues are read through their parent issue

When the primary issue has sub-issues, `issue-reader` SHALL obtain them from the primary issue itself, including each sub-issue's title and description, and MUST read every page when the list is reported as incomplete.

#### Scenario: Issue with sub-issues

- **WHEN** the primary issue has four sub-issues
- **THEN** the titles and descriptions of all four are part of the proposal input

#### Scenario: Incomplete list

- **WHEN** the returned sub-issue list states that more items remain
- **THEN** the skill reads the remaining items before writing the proposal
