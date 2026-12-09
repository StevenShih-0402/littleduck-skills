# Spec Delta

## ADDED Requirements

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
