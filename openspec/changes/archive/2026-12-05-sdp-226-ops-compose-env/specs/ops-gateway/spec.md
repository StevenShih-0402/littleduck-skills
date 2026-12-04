# Spec Delta

## ADDED Requirements

### Requirement: Compose commands receive host-file variables

A host MAY set `compose_env`, mapping environment variable names to files inside `app_dir`. Whenever the gateway runs a `docker compose` command on that host — via `read`, or as a plan step's command, `verify` or rollback — it SHALL read each file's content on the host and pass it as that variable to the compose process, without changing the command's tier. The values MUST NOT be sent to the agent or written to plans or the audit log.

#### Scenario: L0 compose read with an image variable

- **WHEN** host `api-staging` sets `compose_env = { LITTLEDUCK_API_IMAGE = "image.txt" }` and `ldops read api-staging -- docker compose logs --tail 50 api` is run
- **THEN** the gateway runs the compose command on the host with `LITTLEDUCK_API_IMAGE` set from `app_dir/image.txt` and the configured `-f` compose file, and prints the masked output
- **AND** the audit entry records the command and the variable name, not its value

#### Scenario: Rebuild stays L1

- **WHEN** a plan step on that host has `command = ["docker", "compose", "up", "-d", "api"]`
- **THEN** the step is classified L1 and is executed with `LITTLEDUCK_API_IMAGE` set from `image.txt` and `-f` set to the configured compose file

#### Scenario: Variable file missing on the host

- **WHEN** `image.txt` does not exist in `app_dir` and a compose command is run on that host
- **THEN** the compose command is not started and the gateway reports a non-zero exit naming the missing file

#### Scenario: Non-compose commands are unaffected

- **WHEN** `ldops read api-staging -- df -h` is run on a host with `compose_env`
- **THEN** the command runs without the `compose_env` variables

#### Scenario: Agent-supplied env prefix is not special

- **WHEN** the gateway classifies `env LITTLEDUCK_API_IMAGE=x docker compose up -d api`
- **THEN** it is L2 and no compose file or `compose_env` is added to it

### Requirement: compose_env entries are validated

The gateway SHALL reject a host config whose `compose_env` is not a table of strings, whose names are not environment variable names (`[A-Z_][A-Z0-9_]*`), whose names look like secrets (contain `SECRET`, `TOKEN`, `PASS`, `KEY`, `DSN`, `DATABASE_URL` or `CREDENTIAL`), or whose files resolve outside `app_dir` or inside `deny_paths`.

#### Scenario: Secret-looking name rejected

- **WHEN** a host sets `compose_env = { DB_PASSWORD = "pw.txt" }`
- **THEN** the config is rejected, naming `hosts.<name>.compose_env.DB_PASSWORD`, and every host-ops subcommand except `status` and `doctor` exits non-zero

#### Scenario: File outside app_dir rejected

- **WHEN** a host with `app_dir = "/opt/app"` sets `compose_env = { APP_IMAGE = "../other/image.txt" }`
- **THEN** the config is rejected, naming the entry and stating the file must be inside `app_dir`

#### Scenario: Denied file rejected

- **WHEN** `deny_paths` contains `/opt/app/.env` and `compose_env = { APP_IMAGE = ".env" }`
- **THEN** the config is rejected

### Requirement: Container commands are limited to the host's container list

A host MAY set `containers`, a list of container names belonging to it. `docker logs` with a numeric `--tail`/`-n`, without `-f`/`--follow`, naming a single listed container SHALL be L0; any other `docker logs` MUST NOT be L0. When `containers` is set, `docker inspect` SHALL be L0 only if, besides the existing `--format` rule, every named container is listed. When `containers` is not set, `docker logs` SHALL be L2 and `docker inspect` SHALL keep its existing rule.

#### Scenario: Listed container logs

- **WHEN** `containers = ["littleduck-api-staging"]` and the gateway classifies `docker logs --tail 100 littleduck-api-staging`
- **THEN** it is L0

#### Scenario: Unlisted container logs

- **WHEN** `containers = ["littleduck-api-staging"]` and the gateway classifies `docker logs --tail 100 mygo-api`
- **THEN** it is L2 with a reason naming the container list

#### Scenario: Unbounded or following logs

- **WHEN** the gateway classifies `docker logs littleduck-api-staging` or `docker logs -f --tail 10 littleduck-api-staging`
- **THEN** neither is L0

#### Scenario: Inspect outside the list

- **WHEN** `containers = ["littleduck-api-staging"]` and the gateway classifies `docker inspect --format {{.State.Status}} mygo-api`
- **THEN** it is L2

#### Scenario: No container list keeps current behavior

- **WHEN** a host has no `containers` setting
- **THEN** `docker inspect --format {{.State.Status}} any-container` is L0 and `docker logs --tail 10 any-container` is L2

## MODIFIED Requirements

### Requirement: Output is masked before it reaches the agent

The gateway SHALL replace sensitive content in every output with `‹masked›`. Sensitive content: values of variables whose names contain `SECRET`, `TOKEN`, `PASS`, `KEY`, `DSN` or `DATABASE_URL`, or are listed in the role config's `[policy] extra_mask_names`; `Authorization`/`Bearer` values; JWTs; private-key blocks; `ghp_`, `github_pat_`, `glpat-` tokens; `user:password@` in URLs; email addresses. In command output only (not in plan contents, `plan show` or audit argv), the last octet of IPv4 addresses and all but the first three groups of IPv6 addresses SHALL also be masked. `extra_mask_names` SHALL only add masking. Output over 200 lines SHALL keep only head and tail with an omission note.

#### Scenario: Secrets in log lines

- **WHEN** a command's output contains `DATABASE_URL=postgres://app:s3cret@db/app`, `Authorization: Bearer eyJhbGciOi.eyJzdWIi.sig` and `token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789`
- **THEN** the printed output contains none of `s3cret`, `eyJhbGciOi.eyJzdWIi.sig` or `ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789`, and contains `‹masked›`

#### Scenario: Private key block

- **WHEN** output contains a `-----BEGIN OPENSSH PRIVATE KEY-----` … `-----END OPENSSH PRIVATE KEY-----` block
- **THEN** the whole block body is replaced by `‹masked›`

#### Scenario: Long output truncated

- **WHEN** a command prints 1000 lines
- **THEN** the gateway prints the first and last lines with a note of how many lines were omitted, and no more than about 200 lines in total

#### Scenario: Extra mask names

- **WHEN** `[policy] extra_mask_names = ["ECPAY_HASH_IV", "ECPAY_MERCHANT_ID"]` and output contains `ECPAY_HASH_IV=abc123` and `"ECPAY_MERCHANT_ID": "3002607"`
- **THEN** neither `abc123` nor `3002607` is printed, the names stay visible, and the same masking applies to audit entries

#### Scenario: Invalid extra mask name

- **WHEN** `[policy] extra_mask_names` contains a value that is not an environment variable name, such as `"a b"`
- **THEN** the config is rejected, naming `policy.extra_mask_names`

#### Scenario: IP addresses in logs

- **WHEN** output contains `client=203.0.113.45` and `from 2001:db8:85a3:8d3:1319:8a2e:370:7348`
- **THEN** the printed output shows `203.0.113.‹masked›` and `2001:db8:85a3:‹masked›`

#### Scenario: IP kept where the user approves it

- **WHEN** a service-ops plan step runs `cf dns create --type A --name api --content 203.0.113.5` and `ldops plan show` is run
- **THEN** the output shows `203.0.113.5` in full, and the audit entry for the step records it in full

#### Scenario: Non-IP text is kept

- **WHEN** output contains the time `12:34:56`, the version `0.1.0-9f18489` and `1.2.3`
- **THEN** none of them is masked
