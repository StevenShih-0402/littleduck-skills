## MODIFIED Requirements

### Requirement: Ops kit selection installs the gateway and host-ops skills

Selecting `agent-team-ops` SHALL install the files of `agent-team-ops/` as a skip-if-present scaffold plus the skills listed for it in `install.deps` (`ops-gateway`, `host-ops`, `service-ops`), overwriting older copies of those skills. The one exception to skip-if-present is `.claude/settings.json`: when the target already has it, the installer SHALL merge the kit's rules into it — append each `permissions.ask` and `permissions.deny` entry the target lacks, and each kit `hooks.PreToolUse` command the target does not already register for the same matcher — without removing, reordering or changing any existing entry or other key, so that re-running produces the same file. When the existing file is not valid JSON, is not a JSON object, or `python3` is not available, the installer MUST leave the file unchanged, print that the kit rules must be merged by hand, and still finish the rest of the install. It MUST NOT create a `CLAUDE.md`, and MUST NOT require or modify a fullstack or single-side kit already in the target.

#### Scenario: Ops kit alone

- **WHEN** the command is run with `agent-team-ops` against an empty directory
- **THEN** the target contains `.claude/agents/gin.md`, `.claude/agents/replica.md`, `.claude/hooks/guard-ops.sh`, `.claude/settings.json`, `ops/host-ops.example.toml`, `ops/service-ops.example.toml`, `docs/ops-agents.md`, `.claude/skills/ops-gateway/` (including `hooks/guard-secrets.sh`), `.claude/skills/host-ops/` and `.claude/skills/service-ops/`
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

#### Scenario: Existing settings merged

- **WHEN** the target's `.claude/settings.json` is `{"permissions":{"allow":["Bash(npm test)"]}}` and `agent-team-ops` is run
- **THEN** the file still allows `Bash(npm test)`, now also contains every kit `ask` and `deny` rule and the `guard-secrets.sh` hook registrations, and the output reports the settings as merged

#### Scenario: Merge is idempotent

- **WHEN** `agent-team-ops` is run twice against the same target
- **THEN** `.claude/settings.json` is byte-identical after the second run and contains each kit rule exactly once

#### Scenario: Merged project blocks ssh and key reads

- **WHEN** a target with a previous ops install (old `settings.json` without the secret guard) is installed again with `agent-team-ops`, and the hook commands registered in its `.claude/settings.json` are run
- **THEN** a `Read` of `~/.ssh/ops_ed25519` and a `Bash` call `ssh prod-app` are both denied with exit 2, and a `Bash` call `.claude/skills/ops-gateway/bin/ldops status host-ops` is allowed

#### Scenario: Malformed settings left alone

- **WHEN** the target's `.claude/settings.json` is not valid JSON and `agent-team-ops` is run
- **THEN** the file is unchanged, the output says the kit rules must be merged by hand, and the command exits 0 with the rest of the kit installed
