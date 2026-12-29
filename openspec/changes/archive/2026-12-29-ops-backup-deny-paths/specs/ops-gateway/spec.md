# Spec Delta

## ADDED Requirements

### Requirement: Gateway copies of denied files are denied

Every check against `deny_paths` SHALL treat the files the gateway creates next to a denied path (`<path>.ldops-bak-<plan-id>`, its `.absent` marker and `<path>.ldops-tmp.*`) as denied too. Copies of files that are not denied SHALL keep the access of the original.

#### Scenario: Backup of the env file

- **WHEN** `deny_paths` contains `/srv/myapp/.env` and `ldops read production -- cat /srv/myapp/.env.ldops-bak-p-20261229-1` is run
- **THEN** it is refused and no SSH connection is made

#### Scenario: Relative path and tail

- **WHEN** `ldops read production -- tail -n 5 ./.env.ldops-bak-p-20261229-1` is run on the same host
- **THEN** it is refused

#### Scenario: Backup as an upload destination

- **WHEN** a put step has `dest = ".env.ldops-bak-p-20261229-1"` on the same host
- **THEN** `plan save` rejects the plan

#### Scenario: Backup of an allowed file

- **WHEN** `ldops read production -- cat docker-compose.prod.yml.ldops-bak-p-20261229-1` is run and the compose file is not denied
- **THEN** it is L0 and runs

#### Scenario: Similar name is not a gateway copy

- **WHEN** `ldops read production -- cat /srv/myapp/.env.example` is run
- **THEN** it is L0 and runs
