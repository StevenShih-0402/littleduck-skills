# Spec Delta

## ADDED Requirements

### Requirement: secret check and doctor report a malformed services.env

`ldops secret check` SHALL exit non-zero, naming `services.env` and the offending line number, when `services.env` is malformed as defined by the ops-approval capability, without listing partial names or querying any service. `ldops doctor` SHALL, for an enabled service-ops role whose `services.env` exists, report one check line for whether the file parses and fail it when the file is malformed. Neither command MUST print any value.

#### Scenario: secret check on a file with a dangling line

- **WHEN** `services.env` contains `C=line-one` followed by a line `line-two` and `ldops secret check` is run
- **THEN** it exits non-zero naming `services.env` and line 2, runs no service CLI, and prints neither `line-one` nor `line-two`

#### Scenario: doctor on an unclosed quote

- **WHEN** service-ops is enabled and `services.env` contains `A="line-one` with no closing quote
- **THEN** doctor prints a failed check naming `services.env` and line 1 and exits non-zero, without printing `line-one`

#### Scenario: doctor on a well-formed multi-line value

- **WHEN** service-ops is enabled and `services.env` contains a two-line value in double quotes
- **THEN** doctor reports the `services.env` parse check as passed
