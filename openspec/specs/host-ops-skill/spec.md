# host-ops-skill Specification

## Purpose
`host-ops` skill：正式環境主機操作 Agent（Gin）的流程步驟與 playbook，規定它只經網關觀察主機、以計畫回報需要的變更，不自行改動主機或程式碼。

## Requirements

### Requirement: Host-ops work starts with an enablement check

The `host-ops` skill SHALL make the agent run `ldops status host-ops` as its first step and, when host-ops is not enabled, report "未啟用" with the enablement instructions and stop without any other command.

#### Scenario: Not enabled

- **WHEN** the agent follows `host-ops` in a project without `ops/host-ops.toml`
- **THEN** its only gateway call is `ldops status host-ops` and its report states host-ops is not enabled and how to enable it

### Requirement: Plan mode only observes

In plan mode the skill SHALL let the agent run only gateway L0 subcommands (`read`, `env check`, `status`, `doctor`, `audit`), and SHALL have it report the observed state (masked), and for any needed change a list of proposed steps each with target, argv, expected tier, verification and rollback. Until the approval flow exists, the report SHALL present such steps as manual single-line commands for the user.

#### Scenario: Change needed

- **WHEN** the env-name comparison shows `EXPORT_BUCKET` missing on production
- **THEN** the report lists the finding and a proposed step marked L2 with a manual instruction, and the agent does not attempt to modify the host

### Requirement: L0 playbooks cover troubleshooting, env comparison and hardening

The skill SHALL provide three read-only playbooks: troubleshooting (compose status, bounded masked logs, disk, memory, health commands), env-name comparison (`ldops env check`), and a hardening checklist (key-only SSH, firewall, fail2ban, automatic security updates, non-root/read-only/cap-drop containers, docker log size limits) — each executed only through `ldops`.

#### Scenario: Troubleshooting request

- **WHEN** the agent is asked why the production API is down
- **THEN** it runs the troubleshooting playbook's L0 commands through `ldops read` and reports findings with the run commands listed

#### Scenario: Hardening check

- **WHEN** the agent runs the hardening playbook
- **THEN** each checklist item is reported as pass, fail or unknown with the L0 command that produced the evidence

### Requirement: Host-ops never edits code or bypasses the gateway

The skill SHALL state that the agent does not modify code, compose files, CI configuration or deployment scripts, does not call `ssh`, `scp` or any command other than `ldops`, does not read `deny_paths`, and does not attempt to recover masked values; changes to repository files are reported back for a developer agent to make in a PR.

#### Scenario: Compose file needs changing

- **WHEN** troubleshooting shows the compose file needs a new service setting
- **THEN** the agent reports the needed change for a developer agent and does not modify any file
