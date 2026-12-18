## ADDED Requirements

### Requirement: GitHub reference documents releases and read-only repositories

`references/github.md` SHALL list `gh release list` and `gh release view` as L0, the release endpoints on the `gh api` L0 allowlist, and that a repository listed in `readonly_repos` accepts only L0 commands while anything else on it is refused as forbidden and must not be planned.

#### Scenario: Checking the latest release of a release repository

- **WHEN** the agent reads `references/github.md` to find the newest release of a configured `extra_repos` entry
- **THEN** it finds `["gh", "release", "view", "--repo", "<extra repo>"]` and `["gh", "api", "repos/<repo>/releases/latest"]` as L0

#### Scenario: Planning a change on a read-only repository

- **WHEN** the agent considers a `gh secret set` or `gh workflow run` on a repository listed in `readonly_repos`
- **THEN** the reference tells it the gateway refuses the step as forbidden, so it reports the need back instead of saving a plan
