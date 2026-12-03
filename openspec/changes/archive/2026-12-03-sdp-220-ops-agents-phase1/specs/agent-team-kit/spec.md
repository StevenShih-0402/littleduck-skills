# Spec Delta

## MODIFIED Requirements

### Requirement: Agent templates are skipped when the target already defines agents

When a kit is installed, the installer MUST NOT create an agent definition template if the target's `.claude/agents/` already has a file of the same name or, before the install started, a definition carrying the same `<!-- littleduck-role: <role> -->` marker; for fullstack and single-side templates it MUST also skip when the target already had any definition without a role marker. It SHALL report each skipped template with the reason. Other kit files keep skip-if-present.

#### Scenario: Re-run after renaming agents

- **WHEN** a kit was installed, every agent definition in `.claude/agents/` was renamed (for example `hyuse.md` to `hikaru.md`), and the same kit selection is run again
- **THEN** no agent definition with a template file name (such as `hyuse.md` or `chika.md`) is created
- **AND** the renamed agent definitions are unchanged
- **AND** the installer output lists each template agent definition as skipped, naming the role already defined

#### Scenario: Renamed legacy definitions without markers

- **WHEN** a target holds agent definitions installed before role markers existed, renamed and without any marker, and `agent-team-fullstack` is run again
- **THEN** no fullstack agent definition template is created
- **AND** the output lists each as skipped because `.claude/agents/` already has unmarked agent definitions

#### Scenario: Ops template added next to development agents

- **WHEN** a target's `.claude/agents/` holds only development agent definitions (marked or unmarked) and `agent-team-ops` is run
- **THEN** `gin.md` is created

#### Scenario: Renamed ops agent not duplicated

- **WHEN** `gin.md` was renamed to `kuro.md` with its `littleduck-role: host-ops` marker kept, and `agent-team-ops` is run again
- **THEN** no `gin.md` is created and the output names role `host-ops` as already defined

#### Scenario: Agents directory missing or empty

- **WHEN** a kit is installed into a target whose `.claude/agents/` does not exist or contains no `*.md` file
- **THEN** every agent definition template of that kit is created

#### Scenario: Other scaffold files still created when absent

- **WHEN** a kit is run again on a target that has renamed agent definitions but no `.claude/commands/ship-issue.md`
- **THEN** `.claude/commands/ship-issue.md` is created

## ADDED Requirements

### Requirement: Kit agent templates carry a role marker

Every agent definition template in `agent-team-fullstack/` and `agent-team-single-side/` SHALL carry exactly one line `<!-- littleduck-role: <role> -->` directly after its frontmatter, with role `architect`, `backend`, `frontend`, `integrator` or `reviewer` in the fullstack kit, and `architect`, `developer`, `integrator` or `reviewer` in the single-side kit.

#### Scenario: Fullstack markers

- **WHEN** the fullstack kit's agent templates are read
- **THEN** each has exactly one role marker and together they cover `architect`, `backend`, `frontend`, `integrator` and `reviewer`

#### Scenario: Single-side markers

- **WHEN** the single-side kit's agent templates are read
- **THEN** each has exactly one role marker and together they cover `architect`, `developer`, `integrator` and `reviewer`
