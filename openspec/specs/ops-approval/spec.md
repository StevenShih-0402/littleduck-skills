# ops-approval Specification

## Purpose

維運網關 `ldops` 的計畫、核准與執行流程：維運 Agent 只能提出計畫，user 逐次核准後才由網關執行 L1／L2 步驟，並以雜湊、有效期與一次性核准防止計畫被偷換或重複使用。

## Requirements

### Requirement: Plans are saved only after gateway re-classification

`ldops plan save <file>` SHALL parse a TOML plan of `[[steps]]` (each with `id`, `target`, `action` and the action's fields), re-classify every step with the gateway's own rules, record each step's tier as the stricter of the declared and gateway tier, store the plan in the state directory outside the repository, and print a plan id with every step's tier. A step whose `target` is not an enabled target (host or service) of the plan's role MUST make the whole plan rejected.

#### Scenario: Plan saved with stricter tier

- **WHEN** a plan declares step `s1` as L0 with `command = ["docker", "compose", "restart", "api"]`
- **THEN** `plan save` stores `s1` as L1 and prints the plan id with `s1` L1

#### Scenario: Disabled host rejected

- **WHEN** a plan step targets `staging` and `[hosts.staging] enabled = false`
- **THEN** `plan save` exits non-zero, names `staging`, and stores nothing

#### Scenario: Disabled service rejected

- **WHEN** a plan with `role = "service-ops"` has a step targeting `gitlab` and `[services.gitlab] enabled = false`
- **THEN** `plan save` exits non-zero, names `gitlab`, and stores nothing

### Requirement: Plans with forbidden steps are rejected

`plan save` MUST reject the whole plan when any step is classified forbidden, and `run` MUST refuse a forbidden step even if a stored plan contains one.

#### Scenario: Forbidden step

- **WHEN** a plan contains a step `command = ["docker", "compose", "down", "-v"]`
- **THEN** `plan save` exits non-zero, names the step and the forbidden reason, and stores nothing

### Requirement: L2 steps must carry diff, verification and rollback

`plan save` MUST reject a plan in which any L2 step lacks a non-empty `diff`, `verify` or `rollback`. `rollback` SHALL be an argv, `"restore"` (file steps only), a list of such actions run in order, or the literal `"none"` together with a non-empty `rollback_note`; any forbidden rollback command MUST make the plan rejected.

#### Scenario: Missing rollback

- **WHEN** an L2 step has `diff` and `verify` but no `rollback`
- **THEN** `plan save` exits non-zero and names the step and the missing field

### Requirement: plan show prints a stored plan

`ldops plan show <plan-id>` SHALL print every step with its id, target, action, tier, the command or file summary, verification, rollback and approval state (not approved, approved until a time, used, expired), with secrets masked. A rollback given as an action list SHALL be shown action by action, with `"restore"` shown as restoring the pre-upload backup. A step, verification or rollback running `docker compose` on a host with `compose_env` SHALL show which variables are supplied and from which files.

#### Scenario: Show after approval

- **WHEN** L1 steps of plan `p-1` are approved and `ldops plan show p-1` is run
- **THEN** each L1 step shows approved with its expiry time and each L2 step shows not approved

#### Scenario: Action-list rollback

- **WHEN** a `put` step has `rollback = ["restore", ["docker", "compose", "up", "-d"]]` and `ldops plan show` is run
- **THEN** it exits 0 and shows the rollback as restoring the backup followed by `docker compose up -d`

#### Scenario: Compose variables shown

- **WHEN** host `api-staging` sets `compose_env = { LITTLEDUCK_API_IMAGE = "image.txt" }` and a step runs `docker compose up -d api` there
- **THEN** `plan show` lists `LITTLEDUCK_API_IMAGE ← image.txt` for that step and shows no variable value

### Requirement: Approval binds to step content, expires and is single-use

`ldops approve` SHALL record, per approved step, the SHA-256 of the step's canonical content, an expiry of now plus `approval_ttl_minutes`, and an unused flag. A step SHALL be executable only while its current content hash equals the approved hash, the approval has not expired and it has not been used.

#### Scenario: Plan changed after approval

- **WHEN** step `s2` is approved and the stored plan file is then edited to change `s2`'s command
- **THEN** `run` refuses `s2` because the content no longer matches the approval

#### Scenario: Expired approval

- **WHEN** `approval_ttl_minutes = 30` and `run` is attempted 31 minutes after approval
- **THEN** `run` refuses the step as expired and nothing is executed

#### Scenario: Approval used twice

- **WHEN** an approved step has run once and `run` is invoked again for it
- **THEN** the second run is refused as already used

### Requirement: L1 is approved in batch and L2 one step at a time

`approve <plan-id> --tier L1` SHALL approve all L1 steps of the plan at once; `approve <plan-id> --step <id>` SHALL approve exactly one step. The gateway MUST NOT approve more than one L2 step in a single call, and MUST NOT approve L0 or forbidden steps. No configuration SHALL make L1 steps run without approval.

#### Scenario: Batch L1

- **WHEN** a plan has L1 steps `s1`, `s4` and L2 step `s2`, and `approve p-1 --tier L1` is run
- **THEN** `s1` and `s4` are approved and `s2` is not

#### Scenario: L2 batch refused

- **WHEN** `approve p-1 --tier L2` is run
- **THEN** it exits non-zero and states that L2 steps are approved one at a time

### Requirement: run executes approved steps with verification and rollback

`ldops run <plan-id> [--step <id>]` SHALL execute approved steps in plan order (or only the given step), marking each approval used before executing it, and run each step's `verify` after it. When a step or its verification fails, it SHALL run that step's rollback, then the rollbacks of the steps already completed in the same run in reverse order, report each result and stop. Unapproved steps MUST be refused and stop the run without rolling back completed steps. L0 steps need no approval.

#### Scenario: Health check fails after deploy

- **WHEN** an approved step `docker compose up -d` succeeds but its `verify` health check exits non-zero
- **THEN** `run` executes that step's rollback, reports the failed verification and the rollback result, and does not run later steps

#### Scenario: Earlier steps of the run are rolled back in reverse

- **WHEN** step `s1` uploads a new compose file with `rollback = ["restore", ["docker", "compose", "up", "-d"]]` and step `s2` `docker compose up -d` fails its health check in the same run
- **THEN** `run` runs `s2`'s rollback, then restores the previous compose file and runs `docker compose up -d` for `s1`, so the previous version is running again

#### Scenario: Unapproved step stops the run

- **WHEN** `s1` is approved and `s2` is not
- **THEN** `run p-1` executes `s1`, refuses `s2` as not approved and exits non-zero

### Requirement: put uploads repository files inside app_dir

A step with `action = "put"` SHALL upload a file from inside the project (`src`) to a path inside the host's `app_dir` (`dest`), keep the previous remote file as a backup when one exists, and be classified L2. `src` outside the project or `dest` outside `app_dir` or inside `deny_paths` MUST make the plan rejected. `ldops put <plan-id> <step-id>` SHALL run exactly that approved step and refuse a step whose action is not `put`.

#### Scenario: Upload compose file

- **WHEN** an approved put step has `src = "deploy/docker-compose.prod.yml"` and `dest = "docker-compose.prod.yml"`
- **THEN** `run` writes the file to `app_dir/docker-compose.prod.yml` on the host without passing its content through a remote shell command line

#### Scenario: Destination outside app_dir

- **WHEN** a put step has `dest = "/etc/ssh/sshd_config"`
- **THEN** `plan save` rejects the plan

### Requirement: env-push sends secrets without exposing values

A step with `action = "env-push"` SHALL read `<secrets.path>/<host>.env` from the secrets directory outside the repository (`[secrets] source = "dir"`), upload it to the host's `env_file` with mode 600, back up the previous file, and be classified L2. Its output, plan display and audit entries MUST contain only variable names (added, removed, unchanged), never values. `ldops env push <plan-id> <step-id>` SHALL run exactly that approved step.

#### Scenario: Output has no values

- **WHEN** the secrets file contains `DB_PASSWORD=hunter2` and an approved env-push step runs
- **THEN** the output lists `DB_PASSWORD` and neither the output nor `audit.jsonl` contains `hunter2`

#### Scenario: Secrets file inside repository refused

- **WHEN** `[secrets] path` resolves inside the project directory
- **THEN** the gateway refuses env-push steps and states that secrets must live outside the repository

### Requirement: Scripts run only when their hash matches the plan

An `exec` step MAY reference a repository script by `script` with its `script_sha256`; the gateway SHALL recompute the script's SHA-256 at `plan save` and again at `run`, and MUST refuse the step when either differs from `script_sha256`. Such a step is at least L2.

#### Scenario: Script changed after approval

- **WHEN** a script step is approved and the script file is edited before `run`
- **THEN** `run` refuses the step citing the hash mismatch and the script is not executed

### Requirement: Snapshot before the first L2 step when configured

When a target host's `hetzner.snapshot_before_l2 = true`, `run` SHALL create a server image with `hcloud server create-image` for the configured server before executing the first L2 step on that host in the run, and MUST stop without running the L2 step if the snapshot fails. When it is `false` (the example default), no snapshot SHALL be taken.

#### Scenario: Snapshot enabled

- **WHEN** `snapshot_before_l2 = true` and an approved run contains L2 steps `s2` and `s3` on that host
- **THEN** exactly one `hcloud server create-image` runs, before `s2`

### Requirement: Approval and execution are audited

Every `plan save`, `approve`, refusal and executed step (including verification, rollback and snapshot) SHALL append an audit entry carrying the plan id and step id, following the existing audit rules (no raw output, no secret values).

#### Scenario: Approval audited

- **WHEN** `approve p-1 --step s2` succeeds
- **THEN** `audit.jsonl` gains an entry with subcommand `approve`, plan id `p-1`, step `s2` and the approved content hash

### Requirement: A plan belongs to exactly one role

A plan MAY set a top-level `role` of `host-ops` or `service-ops`; a plan without `role` SHALL be treated as `host-ops`. `plan save`, `plan show`, `approve` and `run` SHALL load the configuration of the plan's role and MUST refuse when that role is not enabled. A step whose target belongs to another role MUST make the whole plan rejected.

#### Scenario: Existing host plan without role

- **WHEN** a plan has no `role` and its steps target the enabled host `production`
- **THEN** `plan save` accepts it as a host-ops plan, as before

#### Scenario: Mixed targets rejected

- **WHEN** a plan sets `role = "service-ops"` and one step targets the host `production`
- **THEN** `plan save` exits non-zero, names the step, and stores nothing

#### Scenario: Role disabled after save

- **WHEN** a service-ops plan was saved and `ops/service-ops.toml` is then set to `enabled = false`
- **THEN** `approve` and `run` for that plan exit non-zero and nothing is executed

### Requirement: Secrets are injected through stdin by reference

An `exec` step of a service-ops plan MAY set `stdin_secret = "<NAME>"`. At `run` the gateway SHALL read `NAME` from `<secrets.path>/services.env` (outside the repository) and pass its value to the command on standard input. `plan save` MUST reject the plan when `NAME` is not defined there, when `[secrets]` is not configured or resolves inside the repository, or when `stdin_secret` is used in a host-ops plan.

#### Scenario: Same secret to two services

- **WHEN** `services.env` contains `DEPLOY_KEY=s3cr3t-value` and an approved plan has `gh secret set DEPLOY_KEY` and `woodpecker-cli repo secret add --name DEPLOY_KEY --value @/dev/stdin`, both with `stdin_secret = "DEPLOY_KEY"`
- **THEN** `run` gives `s3cr3t-value` to each command on standard input
- **AND** `s3cr3t-value` appears in neither argv, the printed output, the stored plan, `plan show`, nor `audit.jsonl`

#### Scenario: Unknown secret name

- **WHEN** a step sets `stdin_secret = "MISSING_KEY"` and `services.env` has no such name
- **THEN** `plan save` exits non-zero naming `MISSING_KEY` and stores nothing, without printing any value

### Requirement: Plans must not carry literal secret values

`plan save` MUST reject a service-ops step (including its rollback actions) whose `command` passes a value through a secret-value option (`gh … --body`/`-b`, `glab variable … --value`/`-v`, `woodpecker-cli … --value` with anything other than `@/dev/stdin`) or through a positional argument beyond the secret's name (`gh secret set` and `glab variable set|update` take only the name; `woodpecker-cli repo secret add|update` take none), so secret values can enter a command only through `stdin_secret`. The rejection message MUST NOT repeat the value.

#### Scenario: Literal value in argv

- **WHEN** a step has `command = ["gh", "secret", "set", "DEPLOY_KEY", "--body", "abc"]`
- **THEN** `plan save` exits non-zero, names the step, states that secrets must use `stdin_secret`, and stores nothing

#### Scenario: Literal value as a positional argument

- **WHEN** a step has `command = ["glab", "variable", "set", "DEPLOY_KEY", "s3cr3t-value"]`
- **THEN** `plan save` exits non-zero, names the step, states that secrets must use `stdin_secret`, does not print `s3cr3t-value`, and stores nothing

#### Scenario: Boolean flag before the name does not hide the value

- **WHEN** a step has `command = ["glab", "variable", "set", "-p", "DEPLOY_KEY", "s3cr3t-value"]`
- **THEN** `plan save` rejects the step the same way, because `-p` (`--protected`) takes no value and both `DEPLOY_KEY` and `s3cr3t-value` count as positional arguments

#### Scenario: Name only with stdin_secret

- **WHEN** a step has `command = ["glab", "variable", "set", "DEPLOY_KEY", "--masked", "--description", "deploy key"]` and `stdin_secret = "DEPLOY_KEY"`
- **THEN** `plan save` accepts the step, because `deploy key` is the value of `--description` and `DEPLOY_KEY` is the only positional argument

### Requirement: Approval of a secret step binds to the secret's current value

For a step with `stdin_secret`, the approved content hash SHALL also cover a digest of the referenced secret's current value, so that changing the value in `services.env` after approval makes `run` refuse the step; neither the value nor a reversible form of it SHALL be stored in the approval record.

#### Scenario: Secret changed after approval

- **WHEN** a step with `stdin_secret = "DEPLOY_KEY"` is approved and `DEPLOY_KEY` is then changed in `services.env`
- **THEN** `run` refuses the step because the content no longer matches the approval, and nothing is sent to the service

### Requirement: Approval binds to the host's compose variables

The content hash of a host step SHALL include the target host's `compose_env` setting (variable names and file paths). Changing `compose_env` after approval MUST invalidate the approval of every step on that host.

#### Scenario: compose_env changed after approval

- **WHEN** step `s2` on host `api-staging` is approved and `ops/host-ops.toml` is then edited to point `LITTLEDUCK_API_IMAGE` to another file
- **THEN** `run` refuses `s2` because the content no longer matches the approval

### Requirement: services.env values may span lines inside double quotes

`services.env` SHALL accept one `NAME=value` per line (optional `export ` prefix, `#` comments, blank lines). A value that starts with a double quote MAY continue over following lines until the closing double quote; the value is the text between the quotes with its line breaks kept. Backslashes inside quotes SHALL be kept as written, and single-line values SHALL parse exactly as before.

#### Scenario: Two-line value in double quotes

- **WHEN** `services.env` contains `MINISIGN_SECRET_KEY="untrusted comment: key` on one line and `RWQ-second-line"` on the next, and an approved step has `stdin_secret = "MINISIGN_SECRET_KEY"`
- **THEN** `run` gives `untrusted comment: key` + newline + `RWQ-second-line` on standard input, without the quotes

#### Scenario: Backslash sequences are not unescaped

- **WHEN** `services.env` contains `B="line-one\nline-two"` (a literal backslash and `n`)
- **THEN** the value of `B` is the 18 characters `line-one\nline-two`, unchanged

#### Scenario: Single-line values are unchanged

- **WHEN** `services.env` contains `DEPLOY_KEY=plain`, `export QUOTED="double quoted"` and `SINGLE='single quoted'`
- **THEN** their values are `plain`, `double quoted` and `single quoted`

### Requirement: A malformed services.env is never read partially

When `services.env` has a line that is not a comment, not blank and not the start or continuation of a `NAME=value` entry, a quoted value whose closing quote never appears, or text other than a comment after a closing quote, the gateway SHALL treat the whole file as unreadable: `plan save` with any `stdin_secret` step and `run` of such a step MUST exit non-zero, naming the file and line number, without printing any value and without executing the step.

#### Scenario: Unquoted value continued on the next line

- **WHEN** `services.env` contains `C=line-one` followed by a line `line-two`, and a plan step has `stdin_secret = "C"`
- **THEN** `plan save` exits non-zero naming `services.env` and line 2, stores nothing, and the output contains neither `line-one` nor `line-two`

#### Scenario: Unclosed double quote

- **WHEN** `services.env` contains `A="line-one` and no later closing double quote
- **THEN** `plan save` exits non-zero naming `services.env` and the line where the quote opened

#### Scenario: File broken after approval

- **WHEN** a step with `stdin_secret = "DEPLOY_KEY"` was approved and `services.env` is then edited to contain an unclosed quote
- **THEN** `run` refuses the step, exits non-zero, and nothing is sent to the command

### Requirement: Each line of a multi-line secret is masked in output

When a step's `stdin_secret` value spans several lines, `run` SHALL replace in the command's output both the whole value and every non-blank line of it with the mask, so a CLI that echoes the value line by line does not leak any line.

#### Scenario: CLI echoes one line of the key

- **WHEN** the value of `MINISIGN_SECRET_KEY` is `comment-line` + newline + `RWQ-secret-line` and the command prints `RWQ-secret-line`
- **THEN** the printed output and `audit.jsonl` contain neither `RWQ-secret-line` nor `comment-line`
