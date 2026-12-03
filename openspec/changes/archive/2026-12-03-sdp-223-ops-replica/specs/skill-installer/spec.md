# Spec Delta

## MODIFIED Requirements

### Requirement: Ops kit selection installs the gateway and host-ops skills

Selecting `agent-team-ops` SHALL install the files of `agent-team-ops/` as a skip-if-present scaffold plus the skills listed for it in `install.deps` (`ops-gateway`, `host-ops`, `service-ops`), overwriting older copies of those skills. It MUST NOT create a `CLAUDE.md`, and MUST NOT require or modify a fullstack or single-side kit already in the target.

#### Scenario: Ops kit alone

- **WHEN** the command is run with `agent-team-ops` against an empty directory
- **THEN** the target contains `.claude/agents/gin.md`, `.claude/agents/replica.md`, `.claude/hooks/guard-ops.sh`, `ops/host-ops.example.toml`, `ops/service-ops.example.toml`, `docs/ops-agents.md`, `.claude/skills/ops-gateway/`, `.claude/skills/host-ops/` and `.claude/skills/service-ops/`
- **AND** the target has no `CLAUDE.md`, no `ops/host-ops.toml` and no `ops/service-ops.toml`

#### Scenario: Ops kit after a development kit

- **WHEN** a target already installed with `agent-team-fullstack` (five agent definitions, none named `gin.md`) is installed with `agent-team-ops`
- **THEN** `gin.md` is created and the five existing agent definitions are unchanged

#### Scenario: Gateway updated on re-run

- **WHEN** the target has an outdated `.claude/skills/ops-gateway/` and an edited `.claude/hooks/guard-ops.sh`, and `agent-team-ops` is run again
- **THEN** `.claude/skills/ops-gateway/` is replaced by this repo's version and `guard-ops.sh` is unchanged and reported as skipped

#### Scenario: Replica added to an existing ops install

- **WHEN** a target installed with the previous `agent-team-ops` (with `gin.md` and `ops.md`, no `replica.md`) is installed again
- **THEN** `replica.md`, `ops/service-ops.example.toml` and `.claude/skills/service-ops/` are created, and the existing `gin.md` and `ops.md` are unchanged
