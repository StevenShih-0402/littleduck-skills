# Spec Delta

## ADDED Requirements

### Requirement: Playbooks use gateway-supplied compose variables and container logs

The skill SHALL tell the agent that compose variables listed in the host's `compose_env` are supplied by the gateway, so the agent writes plain `docker compose …` commands and never prefixes them with `env NAME=…` or `-f`. The troubleshooting playbook SHALL read per-container logs with `docker logs --tail N <container>` for containers in the host's `containers` list, and fall back to `docker compose logs --tail N <service>` otherwise.

#### Scenario: Config update on a host with an image variable

- **WHEN** the agent plans a configuration update for a host whose compose file needs `LITTLEDUCK_API_IMAGE` and whose `compose_env` provides it
- **THEN** the plan's rebuild step is `["docker", "compose", "up", "-d", "<service>"]` at L1, without an `env` prefix or `-f`

#### Scenario: Logs for a listed container

- **WHEN** the agent troubleshoots host `api-staging` whose `containers` lists `littleduck-api-staging`
- **THEN** it reads logs with `ldops read api-staging -- docker logs --tail 200 littleduck-api-staging`
