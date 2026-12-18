## ADDED Requirements

### Requirement: GitHub releases are readable at L0

For `github`, `gh release list` without positional arguments and `gh release view` with at most one tag SHALL be L0, with the scope added like other `gh` commands. Any other `gh release` subcommand, including `download`, SHALL stay L2 as an unmatched command. `[policy] extra_l2` applies.

#### Scenario: List releases of an extra repository

- **WHEN** `github` has `repo = "acme/code_city"` and `extra_repos = ["acme/code_city-releases"]`, and `ldops read github -- gh release list --repo acme/code_city-releases --limit 5` is run
- **THEN** the gateway runs it against `acme/code_city-releases` and prints the masked output

#### Scenario: View one release

- **WHEN** the gateway classifies `gh release view v1.2.0 --json assets`
- **THEN** it is L0, and the gateway adds `--repo <configured repo>` when no `--repo` is given

#### Scenario: Download is not a read

- **WHEN** the gateway classifies `gh release download v1.2.0`
- **THEN** it is L2

#### Scenario: Policy tightens release reads

- **WHEN** `[policy] extra_l2 = ["gh release list"]` is set
- **THEN** `gh release list` is L2

### Requirement: Read-only GitHub repositories allow only L0

`[services.github]` MAY set `readonly_repos`. A command whose target repository is listed there SHALL keep its tier when it is L0 and MUST be classified forbidden when it would be L1 or higher, including unmatched commands and commands raised by `extra_l2`, so `read` and `plan save` refuse it. The target is the `--repo`/`-R` value, or `repo` when none is given; for `gh api` it is the repository in a `repos/<repo>` endpoint.

#### Scenario: Release read on a read-only repository

- **WHEN** `extra_repos = ["acme/code_city-releases"]`, `readonly_repos = ["acme/code_city-releases"]`, and `ldops read github -- gh release view --repo acme/code_city-releases` is run
- **THEN** it runs as L0

#### Scenario: Secret change on a read-only repository

- **WHEN** a plan step has `command = ["gh", "secret", "set", "DEPLOY_KEY", "--repo", "acme/code_city-releases"]` with `stdin_secret`
- **THEN** `plan save` rejects the plan as forbidden, naming the read-only repository

#### Scenario: Workflow trigger on a read-only repository

- **WHEN** the gateway classifies `gh workflow run deploy.yml -R acme/code_city-releases`
- **THEN** it is forbidden

#### Scenario: API write on a read-only repository

- **WHEN** the gateway classifies `gh api -X DELETE repos/acme/code_city-releases/releases/1`
- **THEN** it is forbidden, while `gh api repos/acme/code_city-releases/releases` stays L0

#### Scenario: Main repository unaffected

- **WHEN** only `acme/code_city-releases` is read-only and the gateway classifies `gh workflow run deploy.yml` without `--repo`
- **THEN** it is L1 as before

### Requirement: readonly_repos is validated

`[services.github] readonly_repos` SHALL be an optional list whose every entry equals `repo` or an entry of `extra_repos` (compared case-insensitively); any other entry MUST invalidate the whole config. When it is not set, the service's plan digest fields and behavior SHALL stay the same as before.

#### Scenario: Read-only repository not configured

- **WHEN** `repo = "acme/code_city"` and `readonly_repos = ["acme/other"]`
- **THEN** loading the config fails naming `services.github.readonly_repos` and stating it must be `repo` or an `extra_repos` entry

#### Scenario: Existing config keeps its approvals

- **WHEN** a config without `readonly_repos` is loaded after the upgrade
- **THEN** a plan approved before the upgrade still matches its digest

## MODIFIED Requirements

### Requirement: Allowlisted API GETs are L0

Within the configured repository, a `gh api`/`glab api` call SHALL be L0 only when its endpoint is on the built-in allowlist and it uses only read options. Allowlist: `repos/<repo>`, `repos/<repo>/vulnerability-alerts`, `repos/<repo>/automated-security-fixes`, `repos/<repo>/releases`, `repos/<repo>/releases/latest`, `repos/<repo>/releases/<numeric id>`, `repos/<repo>/releases/<numeric id>/assets` and `repos/<repo>/releases/tags/<tag>` for `github`; `projects/<encoded repo>`, `projects/<encoded repo>/pipeline_schedules` for `gitlab`. Any other in-scope call MUST be L2.

#### Scenario: Security settings read

- **WHEN** `github` is configured with `repo = "acme/myapp"` and the gateway classifies `gh api repos/acme/myapp/vulnerability-alerts` or `gh api repos/acme/myapp --jq .security_and_analysis`
- **THEN** each is L0

#### Scenario: GitLab schedules read

- **WHEN** `gitlab` is configured with `repo = "acme/myapp"` and the gateway classifies `glab api projects/acme%2Fmyapp/pipeline_schedules`
- **THEN** it is L0

#### Scenario: Write options keep L2

- **WHEN** an allowlisted endpoint is called with `-X PUT`, `--method POST`, `-f key=value`, `-F key=value`, `--raw-field key=value`, `--field key=value`, `--input -` or `-H "X-HTTP-Method-Override: DELETE"`
- **THEN** it is L2

#### Scenario: Explicit GET stays L0

- **WHEN** the gateway classifies `gh api repos/acme/myapp/automated-security-fixes -X GET`
- **THEN** it is L0

#### Scenario: In-scope endpoint not on the allowlist

- **WHEN** the gateway classifies `gh api repos/acme/myapp/hooks`
- **THEN** it is L2

#### Scenario: Policy still tightens API reads

- **WHEN** `[policy] extra_l2 = ["gh api"]` is set
- **THEN** `gh api repos/acme/myapp/vulnerability-alerts` is L2

#### Scenario: Release endpoints read

- **WHEN** `github` is configured with `repo = "acme/myapp"` and the gateway classifies `gh api repos/acme/myapp/releases --paginate`, `gh api repos/acme/myapp/releases/latest` or `gh api repos/acme/myapp/releases/tags/v1.0.0 --jq .assets`
- **THEN** each is L0

#### Scenario: Release write stays L2

- **WHEN** the gateway classifies `gh api -X POST repos/acme/myapp/releases -f tag_name=v1.0.1`
- **THEN** it is L2
